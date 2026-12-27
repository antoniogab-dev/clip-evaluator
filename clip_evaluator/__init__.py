"""Clip evaluator: the repertoire of what works in Shorts, TikTok and long cuts, for the AIs that pick and
score clips (SupoClip, LongCut and CutForge).

    from clip_evaluator import selection_block, ranking_block, theme_of
    pick_prompt += "\\n\\n" + selection_block("short")
    score_prompt += "\\n\\n" + ranking_block("short", theme_of(topics))
"""

from .prompts import LONG_RULES, SHORT_RULES, format_for, ranking_block, selection_block
from .repertoire import load
from .search import theme_examples, theme_of
from .style import style_hint

__version__ = "0.1.0"
__all__ = ["selection_block", "ranking_block", "format_for", "theme_examples", "theme_of", "style_hint", "load",
           "SHORT_RULES", "LONG_RULES"]
