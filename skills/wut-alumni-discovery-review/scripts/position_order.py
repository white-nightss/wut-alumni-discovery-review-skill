"""Order up to three already attributed positions for the alumni workbook."""

import re
import unicodedata


ROLE_HINT = re.compile(
    r"书记|委员|常委|主任|厅长|局长|校长|院长|部长|处长|所长|市长|省长|县长|区长|镇长|"
    r"董事|总裁|经理|总监|总审计师|行长|会长|主席|顾问|参事|教授|研究员|工程师|导师|巡视员|调研员"
)
MENTOR = re.compile(r"博士生?导师|硕士生?导师|博导|硕导|研究生导师")
TECHNICAL = re.compile(r"教授级高级工程师|正高级工程师|首席教授|特聘教授|特任教授|教授|研究员|高级工程师|讲师|工程师")
COMMITTEE = re.compile(r"关心下一代|关工委|老龄|校友会|学会|协会|行业联盟|教指委|教学指导委员会|"
                       r"评审委员会|评委会|专家委员会|编委会|学术委员会|教授委员会|准则委员会|"
                       r"学位评定委员会|工会")
ADVISORY = re.compile(r"荣誉|名誉|客座|兼职|顾问|理事|委员")
RANK = re.compile(r"^[一二三四]级(?:巡视员|调研员|主任科员)$")
DIRECTOR = re.compile(r"(?:主任(?:委员)?|院长|校长|局长|厅长|处长|部长|所长|行长|馆长|总编辑|检察长)$")
DEPUTY = re.compile(r"(?:副|助理)(?:主任(?:委员)?|院长|校长|局长|厅长|处长|部长|所长|行长|馆长|总编辑|检察长)$")
OPENING = {"(": ")", "（": "）", "[": "]", "【": "】"}
SEPARATORS = set("、,，;；\n")
JOB_SCOPE = (
    (r"^(?:中共中央(?:总书记|政治局常委|政治局委员|书记处书记)|全国人大常委会(?:委员长|副委员长)|"
     r"国务院(?:总理|副总理)|全国政协(?:副)?主席)$", 970),
    (r"^(?:省委书记|自治区党委书记|[一-龥]{0,9}省长|自治区主席|省人大常委会主任|省政协主席)$", 920),
    (r"^(?:省委副书记|省委常委|自治区党委副书记|常务副省长|副省长|省人大常委会副主任|省政协副主席)$", 890),
    (r"^(?:国家[一-龥]{0,12}(?:局长|部长|主任)|[一-龥]{0,10}市委书记|[一-龥]{0,10}(?<!副)市长|市人大常委会主任|市政协主席)$", 845),
    (r"^(?:市委常委|市委副书记|常务副市长|副市长|市人大常委会副主任|市政协副主席)$", 810),
    (r"^(?:[一-龥]{0,10}(?:县委书记|区委书记|县长|区长)|(?:区|县)人大常委会主任|(?:区|县)政协主席)$", 780),
    (r"^(?:县委常委|区委常委|县委副书记|区委副书记|常务副(?:县|区)长|副[县区]长|(?:县|区)政协副主席)$", 745),
)


def _key(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text or "")))


def split_positions(value):
    """Split genuine role separators while retaining institution and parenthetical qualifiers."""
    brackets, buffer, pieces = [], [], []
    for char in str(value or ""):
        if char in OPENING:
            brackets.append(OPENING[char])
        elif brackets and char == brackets[-1]:
            brackets.pop()
        elif not brackets and char in SEPARATORS:
            piece = "".join(buffer).strip()
            if piece:
                pieces.append(piece)
            buffer = []
            continue
        buffer.append(char)
    if piece := "".join(buffer).strip():
        pieces.append(piece)
    return [role for piece in pieces for role in _split_concurrent(piece)]


def _split_concurrent(text):
    depth = 0
    for i, char in enumerate(text):
        if char in OPENING:
            depth += 1
        elif char in OPENING.values():
            depth = max(0, depth - 1)
        if depth or char != "兼":
            continue
        left = text[:i].strip()
        right = text[i + 1:].strip().removeprefix("任")
        if left and right and not right.startswith(("职", "管", "顾", "具", "负责", "主持", "分管")) and (
            ROLE_HINT.search(left) and ROLE_HINT.search(right)
        ):
            return [left, *_split_concurrent(right)]
    return [text]


def _core(role):
    text = _key(role)
    # Parenthetical duties belong to the position, but do not promote it.
    return re.sub(r"\((?:主持工作|代行职责|挂职|兼|聘任|职级|副?[厅处科]级)[^()]*\)$", "", text)


def position_priority(role, unit=None):
    """Display stronger positions first while preserving source order for ties."""
    text = _core(role)
    organization = _key(unit)
    if text.endswith(("博导", "硕导", "生导师", "研究生导师")) or MENTOR.fullmatch(text):
        return 365 if "博" in text else 354
    if COMMITTEE.search(text):
        return 260 if DIRECTOR.search(text) else 230
    for pattern, rank in JOB_SCOPE:
        if re.search(pattern, text):
            if re.search(r"(?:常务)?副(?:市|县|区|省)长$", text) or re.search(r"(?:区|县)政协副主席$", text):
                continue
            return rank
    if re.search(r"常务副市长|副市长|市人大常委会副主任|市政协副主席", text):
        return 810
    if re.search(r"(?:常务)?副(?:区|县)长|(?:区|县)政协副主席", text):
        return 745
    if re.search(r"^(?:全国人大代表|全国政协委员)$", text):
        return 680
    if re.search(r"^(?:国务院参事|国家监察委员会委员)$", text):
        return 675
    if text in {"校党委常委", "学校党委常委"} or (
        text in {"党委常委", "党委委员、常委", "常委"} and "大学" in organization
        and not re.search(r"大学.+(?:学院|研究院|中心|研究所)", organization)
    ):
        return 720
    # Distinguish executive authority from membership in the same body.
    if re.search(r"党委常委$|党组成员$|党委委员$|党工委委员$|(?<!主任)委员$|^常委$", text):
        return 330 if "大学" in organization or "学院" in organization else 510
    if RANK.fullmatch(text):
        return 445 - "一二三四".index(text[0])
    if re.search(r"董事长$|董事会主席$|首席执行官$|总裁$|总经理$", text):
        if re.search(r"副董事长$|副总裁$|副总经理$|助理总经理$", text):
            return 640
        return 715 if re.search(r"董事长$|董事会主席$", text) else 685
    if re.search(r"(?:独立非执行|非执行|独立|执行)?董事$", text):
        return 575
    if "党支部书记" in text:
        return 475
    if re.search(r"党委书记$|党组书记$|党工委书记$|纪委书记$|党总支书记$", text):
        return 725 if text.endswith(("校党委书记", "党组书记")) or (
            "大学" in organization and "学院" not in organization and text == "党委书记"
        ) else 700
    if re.search(r"党委副书记$|党组副书记$|党工委副书记$|纪委副书记$|党总支副书记$", text):
        return 650
    if re.search(r"常务副校\(院\)长|副校\(院\)长", text):
        return 662
    if re.search(r"(?:院长|校长|局长|主任)助理$", text):
        return 480
    if DIRECTOR.search(text):
        if DEPUTY.search(text):
            return 658 if "常务" in text else 640
        if re.search(r"(?:系|中心|处|教研室)主任$", text):
            return 620
        return 705
    if re.search(r"总工程师|总会计师|总经济师|总审计师|总监|首席科学家", text):
        return 610
    if re.fullmatch(r"中国(?:科学院|工程院)院士", text):
        return 590
    if TECHNICAL.search(text):
        if re.search(r"副教授|副研究员|助理研究员|讲师", text):
            return 420
        if grade := re.search(r"([一二三四])级(?:教授|研究员|工程师)", text):
            return 566 - "一二三四".index(grade[1])
        return 560 if not re.search(r"兼职|客座|荣誉|名誉", text) else 395
    return 230 if ADVISORY.search(text) else 250


def _alias(role):
    key = _core(role)
    if key in {"博导", "博士导师", "博士生导师"}:
        return "博士生导师"
    if key in {"硕导", "硕士导师", "硕士生导师"}:
        return "硕士生导师"
    if key in {"院党委书记", "学院党委书记", "党委书记"}:
        return "同单位党委书记"
    if key in {"董事会主席", "董事长"}:
        return "同单位董事长"
    return key


def highest_positions(value, *, unit=None, additional=(), limit=3):
    """Join the highest independent roles and keep source order when equally ranked."""
    roles = [role for text in (value, *additional) for role in split_positions(text)]
    # Drop a generic title when the same appointment includes the documented grade.
    if any(re.fullmatch(r"[一二三四]级教授|首席教授", _key(p)) for p in roles):
        roles = [r for r in roles if _key(r) != "教授"]
    if any(re.fullmatch(r"[一二三四]级研究员", _key(p)) for p in roles):
        roles = [r for r in roles if _key(r) != "研究员"]
    matches = {}
    for n, role in enumerate(roles):
        key = _alias(role)
        if key not in matches:
            matches[key] = (n, role)
        elif len(_key(role)) > len(_key(matches[key][1])):
            matches[key] = (matches[key][0], role)
    ranked = sorted(matches.values(), key=lambda item: (-position_priority(item[1], unit), item[0]))
    return "、".join(role for _, role in ranked[:limit]) or None
