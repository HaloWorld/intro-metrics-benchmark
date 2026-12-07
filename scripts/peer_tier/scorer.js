// Local-only preview. The Python submission command adds uncertainty and permutation tests.
const evidence = JSON.parse(document.getElementById('embedded-papers').textContent);
const edition = document.getElementById('edition');
const result = document.getElementById('score-result');
const file = document.getElementById('prediction-file');
function bisect(sorted, x, includeTies) {
  let lo = 0, hi = sorted.length;
  while (lo < hi) {
    const mid = Math.floor((lo + hi) / 2);
    if (sorted[mid] < x || (includeTies && sorted[mid] === x)) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}
function scorePaperSet(rows, scores) {
  const grades = [...new Set(rows.map(r => r[2]))].sort((a,b) => a-b);
  const groups = grades.map(g => rows.filter(r => r[2] === g));
  const values = groups.map(group => group.filter(r => r[3] && scores.has(r[0]))
    .map(r => scores.get(r[0])).sort((a,b) => a-b));
  let count = 0, value = 0, worst = 0, best = 0;
  for (let l = 0; l < grades.length; l++) for (let h = l+1; h < grades.length; h++) {
    let wins = 0;
    for (const v of values[h]) wins += (bisect(values[l],v,false)+bisect(values[l],v,true))/2;
    const known = values[h].length * values[l].length;
    const all = groups[h].length * groups[l].length;
    value += known ? wins/known : NaN;
    worst += wins/all;
    best += (wins+all-known)/all;
    count++;
  }
  const pct = x => (100*x).toFixed(2)+'%';
  const n = values.reduce((s,v) => s+v.length,0);
  return '同届排对率 '+(Number.isFinite(value) ? pct(value/count) : '待定（至少一档没有分数）')
    +'　有效稿 '+n+' / '+rows.length+'\n'
    +'计入所有缺失配对的逻辑范围 '+pct(worst/count)+' 至 '+pct(best/count)+'。该范围与抽样置信区间分别计算。';
}
function cohort() { return evidence.filter(r => r[1] === edition.value); }
document.getElementById('example').addEventListener('click', () => {
  const rows = cohort(), scores = new Map(rows.filter(r => r[4] !== null).map(r => [r[0],r[4]]));
  result.textContent = scorePaperSet(rows,scores);
});
edition.addEventListener('change', () => {
  file.value = '';
  result.textContent = '已选择 '+edition.value+'。可载入该届早期评审分，或选择本届预测文件。';
});
file.addEventListener('change', async () => {
  try {
    const input = file.files[0];
    if (!input) return;
    const rows = cohort(), ids = new Set(rows.map(r => r[0])), scores = new Map();
    const raw = (await input.text()).trim();
    for (const line of raw ? raw.split(/\r?\n/) : []) {
      const row = JSON.parse(line);
      if (!row || typeof row !== 'object' || Object.keys(row).sort().join(',') !== 'id,score'
          || !ids.has(row.id) || scores.has(row.id) || !Number.isFinite(row.score))
        throw new Error('发现重复 ID、其他届 ID、额外字段或无效分数。');
      scores.set(row.id,row.score);
    }
    result.textContent = scorePaperSet(rows,scores);
  } catch (error) { result.textContent = '文件无法计分。'+error.message; }
});
