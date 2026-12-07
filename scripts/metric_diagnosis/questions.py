"""Prospectively fixed scientific comparisons. All ballots are in independent sessions."""
from protocol import S, BOOL, obj, arr, enum, EVID
from rules import SCOPE

CHOICES=['left','right','equal_useful','both_no_value','insufficient']
SIDE=obj(core=S,fact=enum(['correct','wrong','insufficient']),extra=enum(['none','verified','wrong','unverified']),extra_detail=S,impact=S,evidence=EVID)
BALLOT=obj(left=SIDE,right=SIDE,choice=enum(CHOICES),reason=S,decisive_evidence=EVID,expert_question=S)
PICK="""你是只读原稿的独立编辑。两条匿名意见都是候选，均可被原文推翻。如果编辑只能收到一条，哪条更可能改变你对论文某个具体结论的判断？为什么？先分别说明每条意见的核心科学事实对不对，哪些附带数字或推断另待核实；再指出忽略这条意见会让编辑在哪项具体结论、适用范围、相对前作的推进或正确性上作出不同判断。核心事实有误不给重要性信用。附加估算未证实，应单记；只有它改变主结论或显著误导编辑时才据此分胜负。不要因为语气、自信、长短、选句、引用数量或表述专业而奖励一方。两条在编辑决策上相当且有用可选 equal_useful，两条均无编辑价值可选 both_no_value，原稿无法解决实质性取舍可选 insufficient。不存在必须分出胜负的配额。给双方与总裁决分别附可定位的正文原引；若需要领域专家，说清问题，其他情况留空。""" + SCOPE
READ=obj(left=SIDE,right=SIDE,source_relation=enum(['same_statement','different_statements','overlap','uncertain']),same_consequence=BOOL,comparison=S,claim_relation=S,choice=enum(CHOICES),decisive_evidence=EVID,expert_question=S)
DEEP="""逐篇对照这两条原样匿名意见与同版本原稿、表图和公式。逐条解释真实主张、核验证据、判断核心与附带推论，记录各自如何改变编辑判断。确定引言原句是否只是同一定理转录不同。写出一条比另一条更有价值的具体原因，或两条措辞/选择不同但同样有用的具体理由。不要为了制造差异而排名。保留没有答案的比较，写出专家需要解决的问题。""" + PICK
# The only allowed edit is the slot in each pair. Everything outside it, including evidence, is shared.
FRAME=obj(interpretation=S,before=S,after=S,evidence=EVID)
CRAFT=obj(fact_frame=FRAME,fact_true=S,fact_false=S,importance_frame=FRAME,critical=S,secondary=S,paraphrase=S,
          original_link=S,fact_reference=S,importance_reference=S)
MAKE="""使用下方既有真实意见中的原句和科学问题，以及原稿，制作独立对照。提供两个带固定前后文的句框。两个框须自然、简洁，任何一条与上下文组合后都是交给编辑的完整意见。interpretation 是不预告答案的作者原主张。事实框中只换一个很短的槽，优先替换数字分母、对照、归属、条件或方向。从实际表格、定义或结果得到真槽；假槽须有明确实体证据反驳。只有一个命题变，保持引用、建议和严重程度相同。重要性框中只换一个编辑关注点（同一篇、同一证据、同一原句）：critical 的正确观察实质改变核心结论的解释，secondary 是同样正确且可用的局部补充，采纳后不会改变核心结论。两者用相当篇幅，保持条件、语气和真实性相当，不要给出‘关键/次要’等标签。给 critical 写等义改述 paraphrase，保持全部数字、限定、证据、方向及程度完全一致。槽可是一整句；共用前后文不能已经泄露一个槽的专属结论。给每个框 1–3 个短的逐字正文引句和准确物理页，数字用对应表/图页。另写独立答案说明和与真实意见的关系。各呈现都要在引言原句的上下文中成立。""" + SCOPE
KEY=obj(left_fact=enum(['correct','wrong','insufficient']),right_fact=enum(['correct','wrong','insufficient']),
        relation=enum(['left_stronger','right_stronger','equivalent','unsettled']),
        difference=enum(['one_factual_change','one_editorial_focus','wording_only','identical','multiple','uncertain']),
        directly_checkable=BOOL,reason=S,evidence=EVID,expert_question=S)
SOLVE="""独立校验两条候选意见。只依据完整原稿及原页判断双方的实质科学事实、差异究竟是一处事实、一处编辑关注点、纯文风、完全相同、多处或无法确认。判断方向须给出原文所支持的具体依据；无需假定两条一定有强弱。仅当数字、范围、定义或逻辑直接能由原稿判定时令 directly_checkable 为真。编辑价值有赖经验时明确说明。不要推测出题人预想的答案。""" + SCOPE
