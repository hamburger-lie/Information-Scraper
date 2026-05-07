from app.services.contact_extraction import extract_contacts


def test_extracts_email_variants_and_confidence():
    contacts = extract_contacts("商务合作邮箱 beauty [at] example [dot] com，欢迎品牌合作", "signature")

    assert contacts[0].contact_type == "email"
    assert contacts[0].contact_value == "beauty@example.com"
    assert contacts[0].confidence == "high"


def test_extracts_wechat_qq_phone_and_xhs():
    text = "商务合作 vx: Beauty_2026，QQ：123456789，电话 158-1234-5678，小红书 beauty-note"

    contacts = extract_contacts(text, "signature")
    found = {(item.contact_type, item.contact_value) for item in contacts}

    assert ("wechat", "Beauty_2026") in found
    assert ("qq", "123456789") in found
    assert ("phone", "15812345678") in found
    assert ("xhs", "beauty-note") in found


def test_contact_without_business_keyword_is_medium_confidence():
    contacts = extract_contacts("邮箱 hello@example.com", "signature")

    assert contacts[0].confidence == "medium"


def test_extracts_work_prefix_wechat_from_real_signature():
    text = """护肤成分专家｜美妆打假师｜学生党挖宝机
做全网最真实的美妆护肤测评
只说真话 专业打假
有美妆护肤困扰的宝子评论区留言
工作： bhzmz1818（注明来意）"""

    contacts = extract_contacts(text, "signature")

    assert any(item.contact_type == "wechat" and item.contact_value == "bhzmz1818" and item.confidence == "high" for item in contacts)


def test_email_substring_is_not_extracted_as_wechat():
    text = "商务邮箱：YvonneZhang@whmedia.com.cn"

    contacts = extract_contacts(text, "signature")
    found = {(item.contact_type, item.contact_value) for item in contacts}

    assert ("email", "YvonneZhang@whmedia.com.cn") in found
    assert not any(item[0] == "wechat" for item in found)


def test_extracts_wechat_with_leading_underscore_and_weak_prefix():
    text = "收到喜欢的仙女给个ping～️：_54zhizhiya0120（备注品牌）"

    contacts = extract_contacts(text, "signature")
    found = {(item.contact_type, item.contact_value) for item in contacts}

    assert ("wechat", "_54zhizhiya0120") in found


def test_extracts_multiple_wechat_variants_from_real_style_text():
    text = "豪华浮力群：wuzui131合作+V:Missuaaron"

    contacts = extract_contacts(text, "signature")
    found = {(item.contact_type, item.contact_value) for item in contacts}

    assert ("wechat", "wuzui131") in found
    assert ("wechat", "Missuaaron") in found


def test_normalizes_obfuscated_digits_in_contacts():
    text = "商务微信：ab①②_三四 企鹅：①②③④⑤⑥"

    contacts = extract_contacts(text, "signature")
    found = {(item.contact_type, item.contact_value) for item in contacts}

    assert ("wechat", "ab12_34") in found
    assert ("qq", "123456") in found


def test_extracts_reply_plus_style_wechat():
    text = "直播大号：@韩国有个老板娘回复不及时+：HGLBN-01"

    contacts = extract_contacts(text, "signature")
    found = {(item.contact_type, item.contact_value) for item in contacts}

    assert ("wechat", "HGLBN-01") in found


# --- Real Douyin bio patterns discovered from production data ---


def test_bare_colon_wechat_in_douyin_bio():
    """Bare ：+ ID is very common in Douyin bios (no prefix keyword needed)."""
    cases = [
        ("口红试色粉白皮/偏深唇讲究一个真实试色！！！：psqppssqq", "psqppssqq"),
        ("口红试色机器人，宝藏彩妆挖掘机大油皮｜黄一白｜南方小土豆｜：meiwen334", "meiwen334"),
        ("一起变美：xsliklmq（本人 加了备注一下。", "xsliklmq"),
    ]
    for text, expected in cases:
        contacts = extract_contacts(text, "signature")
        found = {(c.contact_type, c.contact_value) for c in contacts}
        assert ("wechat", expected) in found, f"missed {expected} in: {text}"


def test_id_before_beizhu_suffix():
    """ID followed by （备注品牌）or（备注来意）— reverse of the prefix pattern."""
    cases = [
        ("试色无滤镜苹果前置zzhuihui_(备注品牌）", "zzhuihui_"),
        ("全部无美颜无滤镜宝子们放心看合Y724605185（备注来意）", "Y724605185"),
    ]
    for text, expected in cases:
        contacts = extract_contacts(text, "signature")
        found = {(c.contact_type, c.contact_value) for c in contacts}
        assert ("wechat", expected) in found, f"missed {expected} in: {text}"


def test_brand_docking_prefix():
    """品牌对接：is a common business contact prefix in Douyin bios."""
    text = "口红试色 底妆在小号直播：@连智（底妆版） 品牌对接：5671009"
    contacts = extract_contacts(text, "signature")
    found = {(c.contact_type, c.contact_value) for c in contacts}
    assert ("wechat", "5671009") in found


def test_tongkuan_prefix():
    """同款 + ID is used to share wechat for 'same product' inquiries."""
    text = "坚持品质 良心选品 感谢信任同款xsd20wt"
    contacts = extract_contacts(text, "signature")
    found = {(c.contact_type, c.contact_value) for c in contacts}
    assert ("wechat", "xsd20wt") in found


def test_emoji_envelope_wrapping_contact():
    """💌 envelope emoji wrapping or preceding an ID signals a contact."""
    cases = [
        ("💌QA0777QA 💌", "QA0777QA"),
        ("最爱买买买  💌csddwh11", "csddwh11"),
    ]
    for text, expected in cases:
        contacts = extract_contacts(text, "signature")
        found = {(c.contact_type, c.contact_value) for c in contacts}
        assert ("wechat", expected) in found, f"missed {expected} in: {text}"


def test_he_emoji_prefix():
    """🈴 (合 emoji) is used as shorthand for 合作 wechat prefix."""
    text = "🈴zhaolj1818（本人）"
    contacts = extract_contacts(text, "signature")
    found = {(c.contact_type, c.contact_value) for c in contacts}
    assert ("wechat", "zhaolj1818") in found


def test_hash_separator_after_business_keyword():
    """合作# uses # as separator instead of colon."""
    text = "合作#ss2020678"
    contacts = extract_contacts(text, "signature")
    found = {(c.contact_type, c.contact_value) for c in contacts}
    assert ("wechat", "ss2020678") in found


def test_pointing_emoji_after_id():
    """ID followed by 👆 emoji signals 'look up, this is my contact'."""
    text = "wyc19892011👆"
    contacts = extract_contacts(text, "signature")
    found = {(c.contact_type, c.contact_value) for c in contacts}
    assert ("wechat", "wyc19892011") in found


def test_trailing_bare_id_after_chinese():
    """A bare alphanumeric ID at the end of Chinese text is likely a contact."""
    cases = [
        ("07年大一女生化妆教程 z66333990", "z66333990"),
        ("自用好物在橱窗 已开价jiemo20254685", "jiemo20254685"),
    ]
    for text, expected in cases:
        contacts = extract_contacts(text, "signature")
        found = {(c.contact_type, c.contact_value) for c in contacts}
        assert ("wechat", expected) in found, f"missed {expected} in: {text}"


def test_zhaoshang_and_shanghe_prefixes():
    """招商 and 商合 are common abbreviated business prefixes."""
    cases = [
        ("招商:Mmengmeng116", "Mmengmeng116"),
        ("商合：y-studio888 备注来意", "y-studio888"),
        ("收徒：kcwh222333", "kcwh222333"),
    ]
    for text, expected in cases:
        contacts = extract_contacts(text, "signature")
        found = {(c.contact_type, c.contact_value) for c in contacts}
        assert ("wechat", expected) in found, f"missed {expected} in: {text}"
