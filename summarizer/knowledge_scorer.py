"""
AI 知识评分器 — 用 Claude 对每条知识条目打分并生成中文摘要。

评分维度（总分 10）：
  - 工程实用性（对 AI coding / agentic workflow 的日常帮助）
  - 新颖度（新技术、新工具、新思路）
  - 相关性（Claude / MCP / Memory / Harness / Reasoning 等核心主题）

≥7 分的条目才进入候选池。
"""
import json
import logging
import re
from typing import Dict, List, Optional

import anthropic

logger = logging.getLogger(__name__)

SCORE_THRESHOLD = 7

SYSTEM_PROMPT = """你是一位 AI 工程实践专家，专注于以下领域：
- Claude Code / Claude API / MCP 工具开发
- Agentic workflow / Harness Engineering（多步骤 AI 任务编排）
- Prompt Engineering / Chain-of-Thought / Reasoning 技巧
- Memory 系统（RAG / MemGPT / long-context 管理）
- LLM 最佳实践与工程化落地

你的任务是评估 AI 技术内容对工程师的实用价值。"""

SCORE_PROMPT = """请评估以下内容对 AI 工程师的实用价值，返回 JSON：

标题：{title}
来源：{source}
摘要：{snippet}

评分标准（各项 1-10，最终取均值）：
1. 工程实用性：对日常 AI 开发工作的直接帮助程度
2. 新颖度：是否包含新技术、新工具或新思路
3. 相关性：与 Claude/MCP/Agent/Memory/Reasoning/Prompt 等核心主题的契合度

如果分数 >= 7，额外生成一条 100-150 字的中文核心洞察（insight），格式要求：
- 用 **加粗** 标注对 AI 工程工作最有帮助的关键点（1-2处）
- 说明该技术/工具/思路对实际工作的具体帮助和应用场景
- 语言直接、专业，避免泛泛而谈

返回格式（严格 JSON，不要 markdown 代码块）：
{{
  "scores": {{
    "usefulness": <1-10>,
    "novelty": <1-10>,
    "relevance": <1-10>
  }},
  "final_score": <均值，保留1位小数>,
  "insight": "<核心洞察，仅 final_score >= 7 时填写，其他情况填空字符串>"
}}"""


def score_knowledge_item(
    item: Dict,
    client: anthropic.Anthropic,
    model: str = "claude-haiku-4-5",
) -> Dict:
    """对单条知识条目打分，返回 item 加上 score / insight 字段。"""
    prompt = SCORE_PROMPT.format(
        title=item.get("title", ""),
        source=item.get("source", ""),
        snippet=item.get("snippet", "")[:400],
    )
    try:
        resp = client.messages.create(
            model=model,
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        )
        # 兼容 thinking 模式：跳过 ThinkingBlock，取第一个 type=text block
        text_blocks = [b for b in resp.content if getattr(b, "type", "") == "text"]
        if not text_blocks:
            raise ValueError("No text block in response")
        raw = text_blocks[0].text.strip()
        # 去掉可能的 markdown 代码块
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.MULTILINE).strip()
        # 提取第一个完整 JSON 对象（容错截断）
        brace_start = raw.find("{")
        if brace_start >= 0:
            depth = 0
            end = brace_start
            for i, c in enumerate(raw[brace_start:], brace_start):
                if c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        end = i
                        break
            raw = raw[brace_start:end + 1]
        data = json.loads(raw)
        item = dict(item)
        item["scores"] = data.get("scores", {})
        item["final_score"] = float(data.get("final_score", 0))
        item["insight"] = data.get("insight", "").strip()
    except Exception as e:
        logger.warning(f"Score failed for [{item.get('title', '')}]: {e}")
        item = dict(item)
        item["scores"] = {}
        item["final_score"] = 0.0
        item["insight"] = ""
    return item


def score_and_filter(
    items: List[Dict],
    client: anthropic.Anthropic,
    model: str = "claude-haiku-4-5",
    threshold: float = SCORE_THRESHOLD,
    top_n: int = 3,
) -> List[Dict]:
    """
    批量评分，过滤低分条目，按分数排序，返回 top_n 条。
    """
    scored = []
    for item in items:
        result = score_knowledge_item(item, client, model)
        if result["final_score"] >= threshold:
            scored.append(result)
        logger.debug(
            f"  [{result['final_score']:.1f}] {item.get('title', '')[:60]}"
        )

    scored.sort(key=lambda x: x["final_score"], reverse=True)
    logger.info(
        f"Scored {len(items)} items → {len(scored)} passed threshold {threshold} → returning top {top_n}"
    )
    return scored[:top_n]
