"""根据标题筛选自动推送的主题。"""

import re
from unicodedata import normalize


_CHINESE_TOPICS = re.compile(
    r"人工智能|生成式\s*AI|机器学习|深度学习|大语言模型|大模型|基础模型|语言模型|"
    r"多模态模型|神经网络|自然语言处理|计算机视觉|智能体|智算|具身智能|"
    r"军事|军工|国防|军队|陆军|海军|空军|军演|军舰|航母|战斗机|战机|"
    r"轰炸机|导弹|防空|反导|装甲部队|武装部队|军备|核武|武器系统|作战|战事|战场|停火"
)
_ENGLISH_TOPICS = re.compile(
    r"(?<![a-z0-9])(?:ai|agi|llms?|artificial intelligence|machine learning|deep learning|"
    r"(?:large )?language models?|foundation models?|diffusion models?|neural networks?|"
    r"natural language processing|computer vision|chatgpt|gpt(?:[- ]?\d+[a-z0-9.]*)?|"
    r"openai|deepmind|deepseek|hugging face|"
    r"military|armed forces|army|navy|air force|air defence|air defense|"
    r"defence ministry|defense ministry|ministry of defen[cs]e|department of defen[cs]e|"
    r"defen[cs]e (?:budget|spending|procurement|contractors?)|"
    r"naval|nato|pentagon|warships?|aircraft carriers?|fighter jets?|missiles?|"
    r"battlefield|ceasefires?|nuclear weapons?)(?![a-z0-9])"
)


def is_push_topic(title: str) -> bool:
    """允许标题涉及 AI 或军事的事件，避免正文中的偶然提及触发推送。"""
    normalized = " ".join(normalize("NFKC", title).casefold().split())
    return bool(_CHINESE_TOPICS.search(normalized) or _ENGLISH_TOPICS.search(normalized))
