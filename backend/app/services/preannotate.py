"""智能预标注助手：按 v1.2 颗粒度给出候选要素、标签与关系建议。

纯规则实现，离线可用；所有建议均带命中理由与置信度，最终由人工确认。
"""
import re

from .segmentation import segment_reasoning

_SENTENCE_ENDS = ("。", "！", "？", "!", "?")
_DISCOURSE_NON_O_RE = re.compile(r"^(?:本院|法院)(?:经审理)?认为[，,：:]?$")
_NOUN_PHRASE_END_RE = re.compile(
    r"(?:的|之)(?:合同|约定|规定|义务|行为|事实|条款|关系|证据|请求|主张|损害|责任)[，,；;]?$"
)
_PREFIX_RE = re.compile(r"^(?:本案中|另查明|经审理查明|庭审中|经查|另经查明)[，,：:]?$")
_LEAD_IN_RE = re.compile(
    r"(?:根据|依据|按照)[^，,。！？]{0,12}(?:合同约定|交易习惯|行业惯例|约定|规定)[，,：:]?$"
    r"|(?:依照|依据)[^，,。！？]{0,50}(?:法|条|规定)[，,：:]?$"
)
_TRANSITION_CUE_RE = re.compile(r"^(?:因此|据此|所以|故|由此|因而|由此可见|足以证明)[，,]?")


def _merge_blocks(text: str, blocks: list[dict]) -> list[dict]:
    """把“本案中，”这类过渡块与“...的合同，”这类名词短语块并入下一候选（可连续合并）。"""
    merged: list[dict] = []
    i = 0
    while i < len(blocks):
        current = dict(blocks[i])
        i += 1
        while (i < len(blocks)
               and not current["text"].rstrip().endswith(_SENTENCE_ENDS)
               and (_PREFIX_RE.match(current["text"]) or _NOUN_PHRASE_END_RE.search(current["text"])
                    or _LEAD_IN_RE.search(current["text"]))):
            following = blocks[i]
            current = {
                "start": current["start"],
                "end": following["end"],
                "text": text[current["start"]:following["end"]],
            }
            i += 1
        merged.append(current)
    return merged


def _suggest_label(text: str, next_text: str = "") -> tuple[str, str | None, str, str]:
    """返回 (一级标签, 二级标签, 置信度, 命中理由)。"""
    t = text.strip()

    if _DISCOURSE_NON_O_RE.match(t):
        return "Non-O", None, "high", "命中“本院认为”导语，属于其它非论证成分"
    if re.search(r"(?:判决|裁定)如下", t) or re.match(r"^判处", t):
        return "JD", None, "high", "命中“判决如下/裁定如下/判处”，属于判决结果"
    if re.search(r"争议焦点", t):
        return "IS", None, "high", "命中“争议焦点”，属于争议焦点要素"
    if re.match(r"^综上(?:所述|来看)?[，,：:]?", t):
        return "SS", None, "medium", "命中“综上/综上所述”，属于总结性陈述"
    if re.search(r"本院(?:不予采纳|予以认可)", t):
        return "AS", None, "medium", "命中“不予采纳/予以认可”，属于态度声明"
    if re.match(r"^(?:依照|依据)", t) and re.search(r"(?:判决|裁定)如下", next_text):
        return "JG", None, "high", "位于判决结果前的“依照/依据”，属于判决依据"

    if re.search(r"(?:根据|依据|按照).{0,6}合同约定|双方.{0,6}约定|合同(?:中)?约定|协议约定|该条款.{0,4}(?:理解为|解释为)", t):
        return "SM", "SM-C", "high", "命中“根据合同约定/双方约定”等合同条款线索，建议 SM-C 合同及合同解释"
    if re.search(r"应当理解为|可以解释为|解释为|本意在于", t):
        return "GM", "GM-I", "high", "命中“应当理解为/本意在于”等解释性表述，建议 GM-I 法律解释"
    if re.search(r"交易习惯|行业惯例|行业通常做法", t):
        return "GM", "GM-U", "high", "命中“交易习惯/行业惯例”，建议 GM-U 习惯与行业惯例"
    if re.search(r"公序良俗|公平原则|诚实信用|诚实守信", t):
        return "GM", "GM-M", "high", "命中“公序良俗/诚实信用”等价值表述，建议 GM-M 道德与价值观念"
    if re.search(r"依照.{0,20}(?:法|条|规定)|依据.{0,20}(?:法|条|规定)|根据法律规定|法律明确规定|《[^》]+法》|第[一二三四五六七八九十百千0-9]+条|依法", t):
        return "GM", "GM-L", "high", "命中“依照/依法/第×条”等规范依据线索，建议 GM-L 法律条文"
    if (re.search(r"(?:当事人|公民|法人|自然人|行为人|用人单位|劳动者|出卖人|买受人|任何人).{0,20}(?:应当|不得|必须|禁止|有权|无权|承担)", t)
            or re.search(r"(?:应当|不得|必须|禁止).{0,20}(?:义务|责任|权利)", t)):
        return "GM", "GM-L", "medium", "一般主体 + 应当/不得等规范性表述，倾向 GM-L 法律条文"
    if re.search(r"(?:原告|被告|第三人|上诉人|申请人|被申请人|本案中).{0,15}(?:应|应当|不得|必须|构成|成立|有效|无效|违反|违约|侵害|符合|不符合|承担|驳回|支持)", t):
        return "SM", None, "high", "命中“被告 + 应/构成/违约”等个别评价线索，建议 SM 个别规范判断"
    if re.search(r"(?:原告|被告|第三人|上诉人|申请人|被申请人|本案中).{0,15}(?:已|未|曾|于|向|与|签订|出具|提交|履行|提供|支付|收到|主张|辩称|查明)", t):
        return "SF", None, "high", "命中“原告/被告 + 已/未/签订/提供”等事实叙述线索，建议 SF 个别事实判断"
    if re.search(r"通常|一般情形|经验法则|社会常识|行业知识|科学规律", t):
        return "GF", None, "medium", "命中“通常/经验法则/社会常识”，建议 GF 一般事实判断"
    if re.search(r"(?:应当|不得|必须|禁止)", t):
        return "GM", "GM-L", "medium", "含“应当/不得”等规范模态词，建议 GM-L 法律条文"
    if re.search(r"已|未|查明|签订|提交|履行|提供|支付|出具|主张|辩称", t):
        return "SF", None, "medium", "含事实叙述动词，建议 SF 个别事实判断"
    return "SF", None, "low", "未命中明确规则，默认建议 SF，请人工确认"


def suggest_annotations(text: str) -> dict:
    """对裁判理由文本给出候选要素与关系建议。"""
    blocks = _merge_blocks(text, segment_reasoning(text))
    elements: list[dict] = []
    for index, block in enumerate(blocks):
        next_text = blocks[index + 1]["text"] if index + 1 < len(blocks) else ""
        type_code, subtype_code, confidence, reason = _suggest_label(block["text"], next_text)
        element = {
            "text": block["text"],
            "char_start": block["start"],
            "char_end": block["end"],
            "type_code": type_code,
            "confidence": confidence,
            "reason": reason,
        }
        if subtype_code:
            element["subtype_code"] = subtype_code
        elements.append(element)

    relations: list[dict] = []
    for index in range(1, len(elements)):
        cue = _TRANSITION_CUE_RE.match(elements[index]["text"].lstrip())
        if cue:
            relations.append({
                "type": "S",
                "from_index": index - 1,
                "to_index": index,
                "confidence": "high",
                "reason": f"句首命中“{cue.group(0).rstrip('，,')}”，提示前项支持后项",
            })

    return {"elements": elements, "relations": relations}
