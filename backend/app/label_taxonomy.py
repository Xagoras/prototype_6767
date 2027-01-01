"""v1.2 标签体系统一常量与元数据（后端与前端共用同一套口径）。"""
from copy import deepcopy

VERSION = "v1.2"

PROP_TYPES = {"SF", "GF", "SM", "GM"}
NON_PROP_TYPES = {"IS", "AS", "SS", "JG", "JD", "Non-O"}
GM_SUBTYPES = {"GM-L", "GM-I", "GM-U", "GM-M", "GM-O"}
SM_SUBTYPES = {"SM", "SM-C"}
RELATION_TYPES = {"S", "A", "J", "M", "I"}

_ELEMENTS = [
    {
        "code": "SF", "name": "个别事实判断", "kind": "prop",
        "description": "关于案件中个别对象的事实判断，是规范适用的前提条件。",
        "cues": ["原告已依约提供劳务", "被告尚欠原告劳务报酬11000元"],
    },
    {
        "code": "GF", "name": "一般事实判断", "kind": "prop",
        "description": "为规范适用提供经验或背景支撑的判断（社会常识、经验法则、行业知识、科学规律等）。",
        "cues": ["网络直播平台通常需要投入较多前期成本"],
    },
    {
        "code": "SM", "name": "个别规范判断", "kind": "prop",
        "description": "具体相关主体做出的具有法律意义的评价判断。",
        "cues": ["构成违约", "缺乏事实与法律依据"],
        "subtypes": [
            {
                "code": "SM", "name": "普通个别规范判断",
                "description": "相关主体做出的具有法律意义的评价判断。",
                "cues": ["原告请求支付违约金", "构成违约"],
            },
            {
                "code": "SM-C", "name": "合同及合同解释",
                "description": "来源于合同条款或对合同条款的规范性解释。",
                "cues": ["双方在合同中约定", "根据合同约定", "该条款应理解为"],
            },
        ],
    },
    {
        "code": "GM", "name": "一般规范判断", "kind": "prop",
        "description": "构成法律论证规范基础的判断，是连接个案事实与裁判结论的核心要素。",
        "cues": ["依照《中华人民共和国民法典》第五百零二条规定"],
        "subtypes": [
            {
                "code": "GM-L", "name": "法律条文",
                "description": "属于法源的权威性规范性文件，包括直接引用或直接转述。",
                "cues": ["依照《××法》第×条规定", "根据法律规定"],
            },
            {
                "code": "GM-I", "name": "法律解释",
                "description": "对法律条文含义、适用范围或适用条件所作的解释性判断。",
                "cues": ["应当理解为", "可以解释为", "该条规定的本意在于"],
            },
            {
                "code": "GM-U", "name": "习惯与行业惯例",
                "description": "来源于社会习惯、交易习惯或行业通行规则的规范性判断。",
                "cues": ["按照交易习惯", "行业通常做法是", "依照行业惯例"],
            },
            {
                "code": "GM-M", "name": "道德与价值观念",
                "description": "基于价值判断、公序良俗或基本原则作出的规范性判断。",
                "cues": ["违反公序良俗", "有悖公平原则", "违背诚实信用原则"],
            },
            {
                "code": "GM-O", "name": "其他规范判断",
                "description": "无法稳定归入上述类型的一般规范判断。",
                "cues": ["根据相关政策精神", "依照xxx的管理规定"],
            },
        ],
    },
    {
        "code": "IS", "name": "争议焦点", "kind": "non_prop",
        "description": "法院对案件争议的概括表达，并非一方的主张或意见。",
        "cues": ["本案争议焦点为", "关于……"],
    },
    {
        "code": "AS", "name": "态度声明", "kind": "non_prop",
        "description": "法院对相关主张态度的表达。",
        "cues": ["本院不予采纳。", "本院予以认可。"],
    },
    {
        "code": "SS", "name": "总结性陈述", "kind": "non_prop",
        "description": "法院最后对整体说理的总结。",
        "cues": ["综上，", "综上所述，"],
    },
    {
        "code": "JG", "name": "判决依据", "kind": "non_prop",
        "description": "在总结性陈述后法院作出判决的依据。",
        "cues": ["依照……", "依据……"],
    },
    {
        "code": "JD", "name": "判决结果", "kind": "non_prop",
        "description": "法院最终做出的裁判决定。",
        "cues": ["判决如下：", "裁定如下：", "判处……"],
    },
    {
        "code": "Non-O", "name": "其它非论证成分", "kind": "non_prop",
        "description": "不能归类到前述非论证成分的类型。",
        "cues": ["案件受理费……", "本判决为终审判决。"],
    },
]

_RELATIONS = [
    {
        "code": "S", "name": "支持关系", "arity": 2, "ordered": True,
        "formal": "S(pi, pj)",
        "description": "pi 为 pj 的成立提供理由（实心圆●有向边，支持者→被支持者）。",
    },
    {
        "code": "A", "name": "反对关系", "arity": 2, "ordered": True,
        "formal": "A(po, pc)",
        "description": "po 反对 pc 或支持关系（空心圆○有向边，反对者→被反对者）。",
    },
    {
        "code": "J", "name": "组合关系", "arity": 2, "ordered": False,
        "formal": "J(p1, p2, ..., pn)",
        "description": "多个命题“缺一不可”的合取结构（带+圆节点，无向连线）。",
    },
    {
        "code": "M", "name": "匹配关系", "arity": 2, "ordered": True,
        "formal": "M(ps, pg)",
        "description": "个别判断与一般判断之间的对应（带+圆节点，有向边）。",
    },
    {
        "code": "I", "name": "同一关系", "arity": 2, "ordered": False,
        "formal": "I(p1, p2, ..., pn)",
        "description": "多个命题语义上表达同一判断（矩形框内用“/”分隔）。",
    },
]


def taxonomy_payload() -> dict:
    """返回给前端/测试的 v1.2 标签体系快照。"""
    return {
        "version": VERSION,
        "elements": deepcopy(_ELEMENTS),
        "relations": deepcopy(_RELATIONS),
    }
