"""Future Stage 1B only. The normal entry point reads the local invoice without networking."""

import argparse
from decimal import Decimal
import fcntl
import gzip
import json
from .common import RUN as OUT, order, read, sha, wire, write
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from threading import RLock
from pathlib import Path
import time
from collections import Counter

MAX_BYTES = 140_000_000
COUNT_WORKERS = 5
PAID_WORKERS = 3
from ..data import digest, guarded
from .billing import cost, enforce_limit, text_projection
from .protocol import MODEL, catalog, resolve_slots
from .run_files import require_ready


def payload(m):
    with gzip.open(guarded(OUT / m["path"]), "rb") as f:
        raw = f.read()
    if sha(raw) != m["sha256"]:
        raise ValueError("modified Batch request")
    row = json.loads(raw)
    if (
        row["custom_id"] != m["blind_id"] + "-" + m["arm"] + "-" + m["round"]
        or row["method"] != "POST"
        or row["url"] != "/v1/responses"
    ):
        raise ValueError("wrong Batch request identity")
    b = row["body"]
    if (
        b["model"] != MODEL
        or b["reasoning"] != {"effort": "medium"}
        or b["max_output_tokens"] != m["max_output_tokens"]
        or b.get("tools")
    ):
        raise ValueError("changed experimental controls")
    return row


class SkippedDependency(ValueError):
    pass


def materialize(m, manifest, receipts):
    from .experiment import bind_slots
    from ..engineering import tokenizer

    row = payload(m)
    dep = m["dependency"]
    if dep:
        expected = m["blind_id"] + "-claims-" + m["round"]
        if dep != expected or m["arm"] not in ("B", "D"):
            raise ValueError("cross-paper or cross-round claims")
        front = read(receipts / (dep + ".json"))
        record = manifest[dep]
        if (
            front.get("fingerprint") != dep
            or front.get("template_sha256") != record["sha256"]
            or front.get("sent_sha256") != record["sha256"]
        ):
            raise ValueError("unbound claim receipt")
        if front["status"] != "completed":
            raise SkippedDependency("upstream_" + str(front["status"]))
        if front.get("model") != MODEL or not front.get("response_id") or front.get("route") != "Batch":
            raise ValueError("invalid claims provenance")
        pkt = read(OUT / "packets" / (m["blind_id"] + ".json"))
        try:
            slots = resolve_slots(front["answer"], catalog(pkt["intro"]))
        except ValueError:
            raise SkippedDependency("upstream_invalid_selectors") from None
        if not slots:
            raise SkippedDependency("upstream_" + front["answer"]["status"])
        bind_slots(row, slots)
        if tokenizer()(text_projection(row["body"])) != m["text_o200k"]:
            raise ValueError("bound claims changed dry-run tokens")
    return row, sha((wire(row) + "\n").encode())


def chunks(ids, manifest, limit=MAX_BYTES):
    group = []
    size = 0
    for cid in sorted(ids):
        n = manifest[cid]["bytes"]
        if n > limit:
            raise ValueError("single request exceeds Batch chunk limit")
        if size + n > limit:
            yield group
            group = []
            size = 0
        group.append(cid)
        size += n
    if group:
        yield group


def canary_order(papers):
    return sorted(
        (p["blind_id"] for p in papers if p["cohort"] == "main"), key=lambda k: order(k, "stage1b-canary")
    )


def select_canary(ordered, bindings):
    eligible = [k for k in ordered if all(k + "-" + a + "-r1" in bindings for a in "ABCD")]
    if len(eligible) < 5:
        raise ValueError("fewer than five complete main-cohort canary papers")
    return [k + "-" + a + "-r1" for k in eligible[:5] for a in "ABCD"]


def reserve(ledger, amounts):
    """Idempotent reservations. Keep the full reserve for a missing usage receipt."""
    preview = dict(ledger)
    for cid, amount in amounts.items():
        amount = Decimal(str(amount))
        if amount < 0 or not amount.is_finite():
            raise ValueError("invalid reservation")
        if cid in preview:
            if Decimal(preview[cid]["reserved"]) != amount:
                raise ValueError("changed reservation")
        else:
            preview[cid] = {"reserved": str(amount), "spent": None}
    enforce_limit(v["spent"] if v["spent"] is not None else v["reserved"] for v in preview.values())
    return preview


def provider_input(body, request):
    # The official count action is available only through explicit Stage 1B execution.
    # It must accept the same multimodal input, structured schema and reasoning settings.
    data = {k: body[k] for k in ("model", "input", "reasoning", "text")}
    for attempt in range(5):
        try:
            result = request("POST", "responses/input_tokens", wire(data).encode())
            break
        except RuntimeError as exc:
            if attempt == 4 or not any(
                p in str(exc) for p in ("429", "500", "502", "503", "504", "connection interrupted")
            ):
                raise
            time.sleep(2**attempt * 2)
    n = result.get("input_tokens")
    if result.get("object") != "response.input_tokens" or type(n) is not int or n <= 0:
        raise ValueError("unverified provider token count")
    return n


def counted_charge(m, row, fp, directory, request):
    path = directory / "input-counts" / (fp + ".json")
    if path.is_file():
        saved = read(path)
        count = saved.get("input_tokens")
        if saved.get("request_sha256") != fp or type(count) is not int or count <= 0:
            raise ValueError("invalid cached provider count")
    else:
        count = provider_input(row["body"], request)
        write(path, {"request_sha256": fp, "input_tokens": count})
    return {
        "request_sha256": fp,
        "input_tokens": count,
        "max_output_tokens": m["max_output_tokens"],
        "charge_usd": str(cost(count, m["max_output_tokens"])),
    }


def full_preflight(manifest, directory, request, manifest_sha256):
    def one(item):
        cid, m = item
        row = payload(m)
        if row["custom_id"] != cid:
            raise ValueError("manifest identity mismatch")
        return cid, counted_charge(m, row, m["sha256"], directory, request)

    counted = {}
    work = iter(sorted(manifest.items()))
    with ThreadPoolExecutor(COUNT_WORKERS) as pool:
        pending = {pool.submit(one, item) for _, item in zip(range(COUNT_WORKERS), work)}
        while pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                cid, record = future.result()
                counted[cid] = record
            for _, item in zip(range(len(done)), work):
                pending.add(pool.submit(one, item))
    amounts = {cid: r["charge_usd"] for cid, r in counted.items()}
    total = sum((Decimal(v) for v in amounts.values()), Decimal())
    write(
        directory / "full-input-preflight.json",
        {
            "manifest_sha256": manifest_sha256,
            "total_with_output_caps_usd": str(total),
            "requests": counted,
        },
    )
    enforce_limit(amounts.values())
    return amounts


def exposure(ledger):
    return enforce_limit(v["reserved"] if v["spent"] is None else v["spent"] for v in ledger.values())


def bind_remaining(manifest, directory, ledger, request):
    """Before the first scoring upload, count every materialized scoring request as one set."""
    checked, skipped = {}, {}
    revised = {cid: dict(v) for cid, v in ledger.items()}

    def one(item):
        cid, m = item
        try:
            row, fp = materialize(m, manifest, directory)
        except SkippedDependency as exc:
            return cid, None, str(exc)
        return cid, counted_charge(m, row, fp, directory, request), None

    with ThreadPoolExecutor(COUNT_WORKERS) as pool:
        records = list(
            pool.map(one, [(cid, m) for cid, m in sorted(manifest.items()) if m["arm"] != "claims"])
        )
    for cid, record, reason in records:
        if reason:
            if revised[cid].get("sent_sha256"):
                raise ValueError("submitted dependency changed")
            skipped[cid] = reason
            revised[cid].update(reserved="0", spent="0")
            continue
        fp = record["request_sha256"]
        if revised[cid].get("sent_sha256") not in (None, fp):
            raise ValueError("submitted body changed")
        if revised[cid].get("sent_sha256") and Decimal(revised[cid]["reserved"]) != Decimal(
            record["charge_usd"]
        ):
            raise ValueError("submitted reservation changed")
        revised[cid]["reserved"] = record["charge_usd"]
        checked[cid] = record
    total = sum(
        (Decimal(v["reserved"] if v["spent"] is None else v["spent"]) for v in revised.values()),
        Decimal(),
    )
    write(
        directory / "bound-input-preflight.json",
        {"actual_and_reserved_usd": str(total), "requests": checked, "abstained": skipped},
    )
    exposure(revised)
    write(directory / "budget-ledger.json", revised)
    for cid, reason in skipped.items():
        write(
            directory / (cid + ".json"),
            {
                "fingerprint": cid,
                "status": "dependency_abstained",
                "reason": reason,
                "route": "Batch",
                "template_sha256": manifest[cid]["sha256"],
                "sent_sha256": None,
                "usage": None,
                "answer": None,
            },
        )
    return revised, {cid: r["request_sha256"] for cid, r in checked.items()}


def provider_details(rows, transport):
    """The pinned transport keeps the complete response. Preserve terminal reasons and job ID."""
    from publication_review import batch

    root = transport / sha(batch.encoded_rows(rows))
    if not (root / "state.json").exists():
        return {}, None
    state = read(root / "state.json")
    details = {}
    for name in ("output", "errors"):
        path = root / (name + ".json")
        if not path.exists():
            continue
        for item in read(path):
            response = item.get("response") or {}
            body = response.get("body") or {}
            error = item.get("error") or body.get("error") or {}
            details[item["custom_id"]] = {
                "provider_status": body.get("status"),
                "incomplete_reason": (body.get("incomplete_details") or {}).get("reason"),
                "http_status": response.get("status_code"),
                "error_code": error.get("code") if isinstance(error, dict) else None,
            }
    return details, state.get("job_id")


def run_group(group, bindings, manifest, ledger, directory, run, mutex=None):
    active = [cid for cid in group if cid in bindings]
    if not active:
        return
    mutex = mutex or RLock()
    with mutex:
        if (directory / "fuse.json").exists():
            raise ValueError("persistent budget fuse")
        if all((directory / (cid + ".json")).is_file() for cid in active):
            for cid in active:
                rec = read(directory / (cid + ".json"))
                if (
                    rec["fingerprint"] != cid
                    or rec["template_sha256"] != manifest[cid]["sha256"]
                    or rec["sent_sha256"] != bindings[cid]
                    or ledger[cid].get("sent_sha256") != bindings[cid]
                ):
                    raise ValueError("unbound stored receipt")
            return
    rows = []
    for cid in active:
        row, fp = materialize(manifest[cid], manifest, directory)
        if fp != bindings[cid]:
            raise ValueError("bound body changed")
        rows.append(row)
    if sum(len((wire(row) + "\n").encode()) for row in rows) > MAX_BYTES:
        raise ValueError("batch byte cap")
    lp = directory / "budget-ledger.json"
    with mutex:
        if (directory / "fuse.json").exists():
            raise ValueError("persistent budget fuse")
        exposure(ledger)
        for cid in active:
            if ledger[cid].get("sent_sha256") not in (None, bindings[cid]):
                raise ValueError("submitted body changed")
            ledger[cid]["sent_sha256"] = bindings[cid]
        write(lp, ledger)
    result = run(rows, directory / "transport")
    if set(result) != set(active):
        raise ValueError("incomplete Batch reconciliation")
    metadata, job_id = provider_details(rows, directory / "transport")
    with mutex:
        exceeded = []
        for cid, rec in result.items():
            meta = metadata.get(cid, {})
            rec.update(meta, job_id=job_id)
            if meta.get("provider_status") == "incomplete":
                rec["status"] = "incomplete"
            usage = rec.get("usage")
            if usage is not None:
                actual = cost(
                    usage["input_tokens"],
                    usage["output_tokens"],
                    cache_write=usage["cache_write_tokens"],
                    cached=usage["cached_input_tokens"],
                )
                if actual > Decimal(ledger[cid]["reserved"]):
                    exceeded.append(cid)
                if ledger[cid]["spent"] not in (None, str(actual)):
                    raise ValueError("conflicting usage")
                ledger[cid]["spent"] = str(actual)
                rec["cost_usd"] = str(actual)
        if exceeded:
            write(directory / "fuse.json", {"reason": "usage exceeded hard reservation", "ids": exceeded})
        write(lp, ledger)
        for cid, rec in result.items():
            write(
                directory / (cid + ".json"),
                rec | {"template_sha256": manifest[cid]["sha256"], "sent_sha256": bindings[cid]},
            )
        if exceeded:
            raise ValueError("provider usage exceeded reserved charge")
        exposure(ledger)


def canary_gate(ids, d, manifest, cards):
    from .protocol import check_answer

    counts = Counter()
    states = {}
    for cid in ids:
        rec = read(d / (cid + ".json"))
        m = manifest[cid]
        state = rec["status"]
        if state == "completed":
            state = check_answer(m["arm"], rec["answer"], {}, cards[m["blind_id"]])
        counts[state] += 1
        states[cid] = state
    bad = sum(
        n
        for s, n in counts.items()
        if s not in {"scored", "recognized", "unreadable", "insufficient", "no_prior"}
    )
    return {
        "requests": len(ids),
        "abnormal": bad,
        "counts": dict(counts),
        "statuses": states,
        "threshold": 0.10,
        "pass": len(ids) == 20 and bad * 10 <= len(ids),
    }


def _parallel(groups, worker):
    iterator = iter(groups)
    with ThreadPoolExecutor(PAID_WORKERS) as pool:
        pending = {pool.submit(worker, g) for _, g in zip(range(PAID_WORKERS), iterator)}
        while pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for f in done:
                f.result()
            for _, g in zip(range(len(done)), iterator):
                pending.add(pool.submit(worker, g))


def launch(*, execute=False, authorized=False, preflight_only=False):
    invoice = read(OUT / "billing.json")
    if not execute and not preflight_only:
        return invoice
    if not authorized:
        raise PermissionError("explicit Stage 1B authorization required")
    require_ready(OUT)
    from publication_review import batch

    d = OUT / "receipts"
    d.mkdir(parents=True, exist_ok=True)
    with (d / "launch.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for name in ("fuse", "canary-stop"):
            if (d / (name + ".json")).exists():
                raise ValueError("persistent stop: " + name)
        for name, field in (
            ("request-manifest.json", "manifest_sha256"),
            ("cohorts.lock.json", "cohort_sha256"),
            ("cards.json", "cards_sha256"),
        ):
            if digest(OUT / name) != invoice[field]:
                raise ValueError("frozen experiment changed")
        audit = read(OUT / "audit/retrieval.json")
        if (
            audit["observed_leaks"]
            or audit["unresolved"]
            or audit["paper_count"] < 20
            or audit["cards_sha256"] != invoice["cards_sha256"]
        ):
            raise ValueError("unverified retrieval snapshot")
        manifest = read(OUT / "request-manifest.json")
        lp = d / "budget-ledger.json"
        ledger = read(lp) if lp.exists() else {}
        if set(ledger) - set(manifest) or (not lp.exists() and (d / "transport").exists()):
            raise ValueError("missing ledger")
        exposure(ledger)
        amounts = full_preflight(manifest, d, batch.request, invoice["manifest_sha256"])
        if preflight_only:
            return read(d / "full-input-preflight.json")
        ledger = reserve(ledger, {k: a for k, a in amounts.items() if k not in ledger})
        write(lp, ledger)
        front = {cid: m["sha256"] for cid, m in manifest.items() if m["arm"] == "claims"}
        run_group(sorted(front), front, manifest, ledger, d, batch.run)
        ledger, bindings = bind_remaining(manifest, d, ledger, batch.request)
        papers = read(OUT / "cohorts.lock.json")["papers"]
        canary = select_canary(canary_order(papers), bindings)
        write(d / "canary-plan.json", {"ids": canary})
        run_group(canary, bindings, manifest, ledger, d, batch.run)
        gate = canary_gate(canary, d, manifest, read(OUT / "cards.json"))
        write(d / "canary.json", gate)
        if not gate["pass"]:
            write(d / "canary-stop.json", gate)
            raise ValueError("canary abnormal rate exceeds 10%")
        v1 = sorted(cid for cid in bindings if manifest[cid]["arm"] == "V1")
        others = set(bindings) - set(v1) - set(canary)
        groups = ([v1] if v1 else []) + list(chunks(others, manifest))
        write(
            d / "remainder-plan.json",
            {
                "groups": groups,
                "bytes": [sum(manifest[k]["bytes"] for k in g) for g in groups],
                "concurrency": PAID_WORKERS,
            },
        )
        mutex = RLock()
        _parallel(groups, lambda g: run_group(g, bindings, manifest, ledger, d, batch.run, mutex))
    return ledger


def main():
    ap = argparse.ArgumentParser()
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--execute", action="store_true")
    ap.add_argument("--authorize-paid-stage1b", action="store_true")
    args = ap.parse_args()
    from .bootstrap import environment

    environment()
    answer = launch(execute=args.execute, authorized=args.authorize_paid_stage1b)
    if not args.execute:
        print("Dry run. Estimated USD", answer["expected_usd"], "conservative USD", answer["upper_usd"])


if __name__ == "__main__":
    main()
