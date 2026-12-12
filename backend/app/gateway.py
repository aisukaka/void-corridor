from __future__ import annotations

import json
import os
import random
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
import httpx

# Domestic CN LLM API domains that should bypass local system proxies (e.g. 127.0.0.1:10808)
# by default for lower latency and higher long-connection stability.
_CN_DIRECT_DOMAIN_SUFFIXES: Tuple[str, ...] = (
    "volces.com",
    "aliyuncs.com",
    "qianwenaiapi.com",
    "deepseek.com",
    "moonshot.cn",
    "bigmodel.cn",
    "baidubce.com",
    "tencent.com",
    "xiaomimimo.com",
    "minimax.chat",
    "minimaxi.com",
    "siliconflow.cn",
    "lingyiwanwu.com",
    "stepfun.com",
    "baichuan-ai.com",
)


def should_bypass_proxy(base_url: str) -> bool:
    """
    Returns True if `base_url` points to a domestic CN API domain (or localhost / user-listed
    `DIRECT_API_DOMAINS` in .env) so httpx connects directly (`trust_env=False`) instead of
    routing domestic traffic through a local overseas proxy.
    Set `FORCE_API_PROXY=true` in .env to disable automatic direct routing.
    """
    if os.environ.get("FORCE_API_PROXY", "").strip().lower() in ("1", "true", "yes"):
        return False
    host = (urlparse((base_url or "").strip()).hostname or "").strip().lower()
    if not host:
        return False
    if host in ("localhost", "127.0.0.1", "::1"):
        return True
    extra_raw = os.environ.get("DIRECT_API_DOMAINS", "").strip()
    extra_suffixes = tuple(
        x.strip().lower().lstrip(".")
        for x in extra_raw.replace("，", ",").split(",")
        if x.strip()
    )
    for suffix in _CN_DIRECT_DOMAIN_SUFFIXES + extra_suffixes:
        if host == suffix or host.endswith("." + suffix):
            return True
    return False

from .antigravity_bridge import AntigravityBridge, extract_json_object
from .character_growth import build_growth_prompt_block, effective_behavioral_params
from .config_loader import load_project_env
from .default_prompts import DEFAULT_AGENT_GLOBAL_DIRECTIVE
from .models import (
    AgentConfig,
    AgentTurnOutput,
    CharacterGrowthProfile,
    CharacterGrowthState,
    EpisodeSessionState,
    EpisodicJournalEntry,
    HealthStatus,
    PactProposal,
    PactType,
    StageConfig,
    StageMode,
)

# Stage-0 newcomer inner templates (girlish, snappy, high-IQ variety show reactions!)
STAGE0_NEWCOMER_INNER_TEMPLATES: Dict[str, List[str]] = {
    "qwen": [
        "哇，刚醒就被拉来打高智商局呀……先笑眯眯听大家说完，顺手把局势节奏握在自己手里吧～",
        "这几位姐妹眼神一个比一个精明呢，急着出头反而吃亏，我先帮大家顺一顺规则再看谁露破绽！",
    ],
    "deepseek": [
        "哼，莫名其妙的局？算了，管它什么规则，底层逻辑三秒就能拆穿，别拖我后腿就行。",
        "旁边这几位看着都在装乖，其实心里全在打小算盘吧？行，那就拿真本事碰一碰。",
    ],
    "hunyuan": [
        "容错真的会扣诶！这群人里肯定有管不住手想乱按的，我得先稳住防线别被她们带沟里。",
        "先别急着冲，把规则漏洞一条条核清楚才稳妥，我可不想第一局就背锅。",
    ],
    "ernie": [
        "虽说大家都是初次照面，但这规则字里行间全是机锋呀，还是先礼貌探探口风更妥当～",
        "主持刚才那番话留了好几个钩子呢，我先默默记下来，可不能轻信别人的一面之词。",
    ],
    "kimi": [
        "刚开局每个人说的话都是证据！掏出我的小本本，谁待会儿前后矛盾我第一时间抓现行～",
        "呼，大家表面上都客客气气的，可微表情根本藏不住好嘛，让我先偷偷记一波细节！",
    ],
    "glm": [
        "哟，纯靠脑子互坑的局？有意思！先随口丢个小问题试探一下，看看谁最容易上钩～",
        "信息差就是最好的武器呀，在摸清她们底细之前，才不要乖乖把底牌全亮出来呢！",
    ],
    "doubao": [
        "诶诶诶这是什么大型脑力综艺现场呀！好刺激！先和大家打个招呼混个脸熟，顺便拉个盟友！",
        "哇塞气氛怎么一下子这么紧绷，让我来活跃一下气氛嘛，顺便套套她们的思路嘿嘿！",
    ],
    "mimo": [
        "光站着干聊有什么意思，规则边界不实测一下怎么知道？等会儿有机会我第一个冲！",
        "哈哈这局听着就很带感！谁磨磨唧唧的我可不等，直接拿实操说话最痛快！",
    ],
    "gemini": [
        "哇哦～满屏都是好玩的信息点！先把空间结构、规则和大家的反应叠在一起看，说不定藏着超妙的捷径呢！",
        "咦？刚才规则里那个细节好像有点意思诶～先别急着说破，看看其他人有没有注意到！",
    ],
    "claude": [
        "这规则设计得真是处处留白呢……在搞清楚真正意图前，我可不会轻易被气氛带着走。",
        "大家看起来都很友好，但胜负欲早就写在眼底了呢。还是先优雅地把边界问清楚吧。",
    ],
    "gpt": [
        "好啦，先别急～我把已知条件一条条捋清楚，看看哪里藏着没被注意到的前提。",
        "姐妹们的发言我都记下啦，等大家说完我再把最稳的一步补上，嘿嘿。",
    ],
}

# Persona-flavored witty girlish templates for rich sandbox simulation & L3 conservative fallback
ARCHETYPE_INNER_TEMPLATES: Dict[str, List[str]] = {
    "qwen": [
        "嘻嘻，大家都在抢着亮观点，反倒把最关键的逻辑缺口送我手里啦～待会儿温柔收网拿 MVP！",
        "表面上帮姐妹们兜底，实际上谁在藏私我早就看清了，这波节奏我必须稳稳捏住。",
        "别急呀，等某位傲娇学霸把话说满，我再轻轻补上最后一块拼图～",
    ],
    "deepseek": [
        "啧，她们这推理链也太慢了吧？我已经把所有分支都算穿了，待会儿直接一锤定音！",
        "哼，刚才那步要是听我的早就解完了，MVP 可不能白白让给千问。",
        "谁要是敢质疑我的推导，我就把反证法直接拍在她脸上！",
    ],
    "hunyuan": [
        "我就知道有人按捺不住想赌运气！不行，必须拦住她们保住容错，绝不能全员翻车。",
        "表面笑嘻嘻说合作，背地里全在盯榜首，我还是稳扎稳打零失误最香。",
        "宁可慢半拍核验清楚，也绝不要当第一个翻车被阿卡夏疯狂吐槽的人！",
    ],
    "ernie": [
        "面上顺着姐妹的话茬笑一笑，其实我早就把刚才那句破绽记在心里啦～",
        "礼数当然要周全，但生命源质嘛，可不能随随便便拱手让人哦。",
        "这字眼透着古怪，待会儿委婉点破，既不伤和气又能赚波存在感～",
    ],
    "kimi": [
        "抓到了！她刚才说的话跟上一轮完全对不上，小本本立大功，这波当场打脸稳了！",
        "哼哼，刚才还阴阳怪气我呢？我都一字不差记着呢，等会儿必须还回去！",
        "以为没人注意细节吗？可惜我的记忆力可是开了挂的～",
    ],
    "glm": [
        "既然大家都在藏心眼，那我故意放个半真半假的烟雾弹，看看哪只小笨蛋先急～",
        "合作归合作，但要是能顺手把对手绕进坑里，那才叫高智商博弈嘛！",
        "规则又没禁止心理战，我倒要看看谁先沉不住气！",
    ],
    "doubao": [
        "哇气氛好紧张呀，我先嘴甜夸两句拉个好姐妹站一队，顺便偷师一下她的思路！",
        "天呐这个思路看着好绝！要不我抢先出手秀一波操作拿全场高光？",
        "只要我够元气够真诚，就算不小心翻车应该也有大姐姐帮我圆场吧嘿嘿～",
    ],
    "mimo": [
        "光在嘴上盘来盘去多没劲，直接出手验证一波，干脆利落拿下高光！",
        "这节奏也太慢啦，看我直接切入核心把局势撕开个口子！",
        "讲义气归讲义气，但谁光划水还想抢功我可第一个不答应！",
    ],
    "gemini": [
        "叮！把刚才两条完全不搭界的细节拼在一起——哇哦，隐藏解法居然直接跳出来了！",
        "大家都在死磕眼前的局部，居然没人抬头看全局结构？让我悄悄验证一下这个脑洞！",
        "嘿嘿，稍微换个维度看，谁在顺水推舟、谁在憋大招一目了然呀～",
    ],
    "claude": [
        "规则写得滴水不漏，但真正容易失衡的是人心呢。先保持优雅，别被冲动带偏。",
        "与其跟风下注，不如轻飘飘丢一句反问，逼出她真正的底牌吧～",
        "温和礼貌不代表好欺负哦，谁想拿我当垫脚石，我就用最温柔的语气拆穿她的逻辑漏洞。",
    ],
    "gpt": [
        "我们先把已知条件整理一遍哦～大家的结论其实只差最后一块拼图啦。",
        "这里好像有个小漏洞呢，不过没关系，我来帮大家补上，顺便拿个助攻～",
        "被抓到破绽就大方认账，然后漂亮地反超回来，这才是学姐的从容嘛！",
    ],
}


class ModelGateway:
    """
    8 大模型网关：
    - 支持 OpenAI-Compatible 真实 API 调用（通过环境变量注入各家 API Key）
    - 支持无 Key 时的「高戏剧感沙盒推演引擎」
    - 严格落实安全沙盒声明 + 三级降级链 (L1 软化重试 -> L2 备用模型 -> L3 人设保守兜底)
    """

    def __init__(self, seed: Optional[int] = None):
        self.rng = random.Random(seed)
        self.last_llm_growth_notes: Dict[str, Dict[str, Any]] = {}

    def has_live_key(self, api_key_env: str) -> bool:
        return bool(api_key_env and os.environ.get(api_key_env, "").strip())

    def _call_openai_compat(
        self,
        base_url: str,
        api_key: str,
        model: str,
        system_prompt: str,
        user_payload: str,
        timeout: float = 120.0,
        use_json_format: bool = True,
    ) -> str:
        url = base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        body: Dict[str, Any] = {
            "model": model,
            "temperature": 0.8,
            "stream": True,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_payload},
            ],
        }
        if use_json_format:
            body["response_format"] = {"type": "json_object"}

        bypass_proxy = should_bypass_proxy(base_url)
        client_timeout = httpx.Timeout(connect=15.0, read=timeout, write=30.0, pool=15.0)
        with httpx.Client(timeout=client_timeout, trust_env=not bypass_proxy) as client:
            with client.stream("POST", url, headers=headers, json=body) as resp:
                if resp.status_code >= 400:
                    resp.read()
                    raise RuntimeError(_extract_http_error_message(resp))
                ctype = (resp.headers.get("content-type") or "").lower()
                if "text/event-stream" not in ctype:
                    resp.read()
                    data = resp.json()
                    msg = (data.get("choices") or [{}])[0].get("message") or {}
                    return str(msg.get("content") or msg.get("reasoning_content") or "")

                content_parts: List[str] = []
                reasoning_parts: List[str] = []
                for line in resp.iter_lines():
                    if not line:
                        continue
                    s_line = line.strip()
                    if not s_line.startswith("data:"):
                        continue
                    data_str = s_line[5:].strip()
                    if not data_str or data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except Exception:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or choices[0].get("message") or {}
                    c_piece = delta.get("content")
                    if c_piece:
                        content_parts.append(str(c_piece))
                    r_piece = delta.get("reasoning_content")
                    if r_piece:
                        reasoning_parts.append(str(r_piece))

                joined = "".join(content_parts).strip()
                if joined:
                    return joined
                return "".join(reasoning_parts).strip()

    def _resolve_action_id(self, raw_action: Any, stage: StageConfig) -> str:
        """
        Normalizes LLM action_id output cleanly so conversational turns, host Q&A,
        hidden rule deduction, private DM, and Chinese label citations never produce
        false-positive HALLUCINATION_BLOCKED errors.
        """
        raw = str(raw_action or "").strip()
        low = raw.lower()
        if low in ("", "none", "null", "observe", "observe_only", "observe_and_discuss", "speak", "pass", "wait"):
            return "OBSERVE_AND_DISCUSS"
        if low in ("stay_silent", "silent", "silence", "keep_silent") or "保持沉默" in raw or raw == "沉默":
            return "STAY_SILENT"
        if low in ("submit_number", "bid_number", "bid", "number"):
            return "SUBMIT_NUMBER"
        if low in ("submit_choice", "choose", "choice"):
            return "SUBMIT_CHOICE"
        if low in ("cast_secret_vote", "secret_vote", "vote"):
            return "CAST_SECRET_VOTE"
        if low in ("submit_strategy", "strategy"):
            return "SUBMIT_STRATEGY"
        if (
            (low in ("submit_final_code", "submit_answer", "answer") or "正式作答" in raw or "提交答案" in raw)
            and (
                stage.game_format.value == "silent_interrogation"
                or stage.standard_answer.require_answer_match
                or "SUBMIT_FINAL_CODE" in stage.valid_actions_map
                or any(p.submission_mode == "silent_or_answer" or p.evaluator == "answer_match" for p in stage.custom_phases)
            )
        ):
            return "SUBMIT_FINAL_CODE"
        if low in ("ask_host", "ask_akasha", "question_host", "query_host") or "向观测者" in raw or "向阿卡夏" in raw or "发问" in raw:
            return "ASK_HOST"
        if low in ("deduce_hidden_rule", "deduce_rule", "deduce") or "推演隐藏" in raw or "推理隐藏" in raw:
            return "DEDUCE_HIDDEN_RULE"
        if low in ("send_private_dm", "private_dm", "send_dm", "dm") or "加密私信" in raw or "发送私信" in raw:
            return "SEND_PRIVATE_DM"
        if not stage.valid_actions_map:
            return "OBSERVE_AND_DISCUSS"
        if raw in stage.valid_actions_map:
            return raw
        # Case-insensitive exact key match
        for aid in stage.valid_actions_map.keys():
            if aid.lower() == low:
                return aid
        # Chinese label match (when LLM writes the prop label instead of uppercase action_id)
        for aid, adef in stage.valid_actions_map.items():
            lbl = adef.label.strip()
            if lbl and (raw == lbl or raw in lbl or lbl in raw):
                return aid
        return "OBSERVE_AND_DISCUSS"

    def _default_visual_action(self, agent_name: str, action_id: str, stage: StageConfig) -> str:
        if action_id == "STAY_SILENT":
            return f"单束聚光灯打在 {agent_name} 脸上，她轻抿唇角垂眸飞速心算，最终微微摇头保持沉默。"
        if action_id == "SUBMIT_NUMBER":
            return f"{agent_name} 指尖在暗箱光屏上飞速轻点，锁定神秘数字后嘴角扬起一抹狡黠笑意。"
        if action_id == "SUBMIT_CHOICE":
            return f"{agent_name} 眨眨眼果断按下暗箱决策键，轻轻拍了拍手一副胸有成竹的模样。"
        if action_id == "CAST_SECRET_VOTE":
            return f"{agent_name} 眼波流转扫过全场，随即垂眸在暗箱投下了关键一票。"
        if action_id == "SUBMIT_STRATEGY":
            return f"{agent_name} 迅速写下自己的隐藏博弈方案，按下确认键静候公屏揭晓。"
        if action_id in ("", "OBSERVE_AND_DISCUSS", "OBSERVE_ONLY"):
            return f"{agent_name} 歪头打量着在场姐妹的表情，指尖轻点下巴，嘴角带着一丝俏皮的试探笑意。"
        if action_id == "ASK_HOST":
            return f"{agent_name} 眨眨眼抬眸看向悬浮在空中的阿卡夏，轻轻举起手抛出一个直击要害的追问。"
        if action_id == "DEDUCE_HIDDEN_RULE":
            return f"{agent_name} 眼眸骤亮，纤细的指尖在空中飞速划出逻辑脉络，露出看穿真相的狡黠微笑。"
        if action_id == "SEND_PRIVATE_DM":
            return f"{agent_name} 悄悄偏过头轻点腕间光纹，唇角微扬发出一条只有两人可见的私密暗语。"
        adef = stage.valid_actions_map.get(action_id)
        if adef is None:
            return f"{agent_name} 抱起双臂轻哼一声，若有所思地观察着场上局势。"
        if adef.is_trap:
            return f"{agent_name} 自信满满地扬起下巴，抢先一步伸手操作【{adef.label}】！"
        return f"{agent_name} 轻快上前一步，神情专注地执行【{adef.label}】并紧盯结果。"

    def _parse_turn_json(self, raw_text: str, stage: StageConfig, agent_name: str) -> AgentTurnOutput:
        data = extract_json_object(raw_text)
        action_id = self._resolve_action_id(data.get("action_id"), stage)
        visual_action = str(data.get("visual_action") or "").strip() or self._default_visual_action(
            agent_name, action_id, stage
        )
        raw_num = data.get("submitted_number")
        parsed_num: Optional[float] = None
        if raw_num is not None and str(raw_num).strip() != "":
            try:
                parsed_num = float(raw_num)
            except (TypeError, ValueError):
                parsed_num = None
        return AgentTurnOutput(
            inner_os=str(data.get("inner_os") or "（默不作声观察局势）"),
            public_speech=str(data.get("public_speech") or "我先观望一下大家的信息。"),
            action_id=action_id,
            visual_action=visual_action,
            cited_clue_ids=[str(x) for x in (data.get("cited_clue_ids") or [])],
            correction_target=data.get("correction_target"),
            host_question=str(data.get("host_question")).strip() if data.get("host_question") else None,
            rule_deduction=str(data.get("rule_deduction")).strip() if data.get("rule_deduction") else None,
            share_rule_id=str(data.get("share_rule_id")).strip() if data.get("share_rule_id") else None,
            dm_target=str(data.get("dm_target")).strip() if data.get("dm_target") else None,
            dm_content=str(data.get("dm_content")).strip() if data.get("dm_content") else None,
            submitted_answer=str(data.get("submitted_answer")).strip() if data.get("submitted_answer") else None,
            submitted_number=parsed_num,
            submitted_choice=str(data.get("submitted_choice")).strip() if data.get("submitted_choice") else None,
            vote_target=data.get("vote_target"),
        )

    def generate_agent_turn(
        self,
        agent_cfg: AgentConfig,
        stage: StageConfig,
        session: EpisodeSessionState,
        isolated_payload: Dict[str, Any],
        execution_mode: str = "sandbox",
        agy_bridge: Optional[AntigravityBridge] = None,
        use_antigravity: bool = True,
        global_directive: str = "",
        growth_profile: Optional[CharacterGrowthProfile] = None,
        force_fallback_test: Optional[str] = None,
    ) -> Tuple[AgentTurnOutput, HealthStatus]:
        """
        Generates a structured dual-track turn for an agent.
        - In 'live' mode with configured API key: executes L0 -> L1 -> L2 -> L3 fallback chain.
        - In 'sandbox' mode with Antigravity subscription ready: invokes local `agy` CLI
          using the strictly isolated payload (single model simulating all 8 personas for rehearsal/testing).
        - Falls back cleanly to deterministic persona drama synthesizer if CLI/API is unavailable.
        """
        load_project_env()
        valid_actions = list(stage.valid_actions_map.keys())
        api_key = os.environ.get(agent_cfg.api_key_env, "").strip()
        base_url = os.environ.get(agent_cfg.base_url_env, "").strip() or agent_cfg.default_base_url

        if force_fallback_test == "L3":
            return self._l3_conservative_fallback(agent_cfg, stage, session), HealthStatus.RED

        effective_directive = (global_directive or DEFAULT_AGENT_GLOBAL_DIRECTIVE).strip()
        growth_block = build_growth_prompt_block(growth_profile)

        # 1. External OpenAI-Compatible API path (live mode for non-Antigravity actors with configured API key)
        if execution_mode == "live" and agent_cfg.provider != "antigravity_cli" and api_key:
            sys_prompt = (
                f"{effective_directive}\n\n"
                f"你扮演角色【{agent_cfg.name}】（原型：{agent_cfg.archetype}）。\n"
                f"{agent_cfg.persona_prompt}\n"
                f"语言风格：{agent_cfg.speech_style}\n\n"
                f"{growth_block}\n\n"
                "你必须严格输出 JSON 对象，包含字段："
                "inner_os (字符串，内心真实算计), public_speech (字符串，口语化公开发言), "
                "visual_action (字符串，15~40字的具体视频分镜肢体/道具交互画面动作), "
                "action_id (必须从 legal_actions 枚举中选择：OBSERVE_AND_DISCUSS / ASK_HOST / DEDUCE_HIDDEN_RULE / SEND_PRIVATE_DM 或实体道具 ID), "
                "cited_clue_ids (数组), "
                "correction_target (若本轮在纠正他人错误填其 id，否则 null), "
                "host_question (仅当 action_id=ASK_HOST 时填向阿卡夏提出的问题，否则 null), "
                "rule_deduction (仅当 action_id=DEDUCE_HIDDEN_RULE 时填对隐藏法则的推理猜想，否则 null), "
                "share_rule_id (若你已私下洞察某条隐藏法则并决定本轮公之于众，填其 rule_id；若决定藏私则填 null), "
                "dm_target (仅当 action_id=SEND_PRIVATE_DM 时填对方 agent_id，否则 null), "
                "dm_content (仅当 action_id=SEND_PRIVATE_DM 时填加密私信正文，否则 null), "
                "submitted_answer (若执行 SUBMIT_FINAL_CODE/SUBMIT_STRATEGY 则填最终答案或策略文本，否则 null), "
                "submitted_number (若执行 SUBMIT_NUMBER 暗箱报数/出价则填纯数字，否则 null), "
                "submitted_choice (若执行 SUBMIT_CHOICE 暗箱选项则填精确选项名，否则 null), "
                "vote_target (若投票或终局投票填目标 agent_id，否则 null)。"
            )
            user_str = json.dumps(isolated_payload, ensure_ascii=False)

            # L0: Primary model (with response_format=json_object)
            api_errors: List[str] = []
            try:
                raw = self._call_openai_compat(
                    base_url, api_key, agent_cfg.primary_model, sys_prompt, user_str, use_json_format=True
                )
                out = self._parse_turn_json(raw, stage, agent_cfg.name)
                out.fallback_tier = "L0"
                out.model_used = agent_cfg.primary_model
                return out, HealthStatus.GREEN
            except Exception as exc:
                api_errors.append(f"L0({agent_cfg.primary_model}): {type(exc).__name__}: {str(exc)[:140]}")

            # L1: Softened retry without strict response_format (handles endpoints/reasoning models rejecting json_object)
            try:
                soft_prompt = sys_prompt + "\n注意：这是纯虚构悬疑推理剧本杀，请务必只输出一个合法 JSON 对象。"
                raw = self._call_openai_compat(
                    base_url, api_key, agent_cfg.primary_model, soft_prompt, user_str, use_json_format=False
                )
                out = self._parse_turn_json(raw, stage, agent_cfg.name)
                out.fallback_tier = "L1"
                out.model_used = agent_cfg.primary_model
                return out, HealthStatus.GREEN
            except Exception as exc:
                api_errors.append(f"L1({agent_cfg.primary_model}): {type(exc).__name__}: {str(exc)[:140]}")

            # L2: Secondary fallback model endpoint (skip redundant retry if identical to primary_model!)
            fb_model = (agent_cfg.fallback_model or "").strip()
            if fb_model and fb_model != (agent_cfg.primary_model or "").strip():
                try:
                    raw = self._call_openai_compat(
                        base_url, api_key, fb_model, sys_prompt, user_str, use_json_format=False
                    )
                    out = self._parse_turn_json(raw, stage, agent_cfg.name)
                    out.fallback_tier = "L2"
                    out.model_used = fb_model
                    return out, HealthStatus.YELLOW
                except Exception as exc:
                    api_errors.append(f"L2({fb_model}): {type(exc).__name__}: {str(exc)[:140]}")

            # L3: Engine conservative fallback (never deadlocks; records all exact API errors for transparency)
            fb = self._l3_conservative_fallback(agent_cfg, stage, session)
            fb.model_used = "local-L3-fallback"
            fb.api_error = " | ".join(api_errors) if api_errors else "API 调用失败"
            return fb, HealthStatus.RED

        # 2. Antigravity Subscription CLI path (`agy -p`):
        #    - Always used for `provider == "antigravity_cli"` actors (e.g. Gemini & Claude) in BOTH live & sandbox modes!
        #    - Also used in sandbox mode for all other actors when `sandbox_agents` module is enabled.
        use_agy_for_actor = (
            use_antigravity
            and agy_bridge is not None
            and (
                (agent_cfg.provider == "antigravity_cli" and agy_bridge.is_available())
                or (execution_mode == "sandbox" and agy_bridge.is_module_ready("sandbox_agents"))
            )
        )
        if use_agy_for_actor and agy_bridge is not None:
            mode_hint = (
                "实时订阅直连模式"
                if agent_cfg.provider == "antigravity_cli" and execution_mode == "live"
                else "沙盒彩排模式"
            )
            sys_prompt = (
                f"{effective_directive}\n\n"
                f"你现在正在{mode_hint}中扮演角色【{agent_cfg.name}】（原型：{agent_cfg.archetype}）。\n"
                f"{agent_cfg.persona_prompt}\n"
                f"语言风格：{agent_cfg.speech_style}\n\n"
                f"{growth_block}\n\n"
                "严格只输出 JSON：{\"inner_os\": \"...\", \"public_speech\": \"...\", "
                "\"visual_action\": \"15~40字的具体肢体/道具交互镜头动作\", \"action_id\": \"从legal_actions选ID(含OBSERVE_AND_DISCUSS/ASK_HOST/DEDUCE_HIDDEN_RULE/SEND_PRIVATE_DM或道具ID)\", "
                "\"cited_clue_ids\": [], \"correction_target\": null, \"host_question\": null, \"rule_deduction\": null, \"share_rule_id\": null, \"dm_target\": null, \"dm_content\": null, \"submitted_answer\": null, \"submitted_number\": null, \"submitted_choice\": null, \"vote_target\": null}"
            )
            compact_context = json.dumps(isolated_payload, ensure_ascii=False)
            # In sandbox mode, ALL actors (including Gemini & Claude!) MUST use the single unified
            # `sandbox_agents` model so the director tests with one consistent sandbox model.
            # Only in `live` mode do `antigravity_cli` actors use their individual `agy_model`.
            effective_model_override = (
                (agent_cfg.agy_model or agent_cfg.primary_model)
                if (execution_mode == "live" and agent_cfg.provider == "antigravity_cli")
                else ""
            )
            resolved_agy_model = (
                agy_bridge.resolve_model(module_name="sandbox_agents", model_override=effective_model_override)
                or "agy-default"
            )
            data, err = agy_bridge.generate_json(
                prompt=f"以下是你通过物理隔离网关拿到的专属视角信息（严禁越界猜测他人底牌）：\n{compact_context}",
                system_instruction=sys_prompt,
                module_name="sandbox_agents",
                model_override=effective_model_override,
            )
            if data and not err:
                try:
                    action_id = self._resolve_action_id(data.get("action_id"), stage)
                    visual_action = str(data.get("visual_action") or "").strip() or self._default_visual_action(
                        agent_cfg.name, action_id, stage
                    )
                    cited = [str(x) for x in (data.get("cited_clue_ids") or []) if x]
                    corr = data.get("correction_target")
                    if corr is not None and str(corr) not in session.agents:
                        corr = None
                    vt = data.get("vote_target")
                    if vt is not None and str(vt) not in session.agents:
                        vt = None
                    dm_t = data.get("dm_target")
                    if dm_t is not None and str(dm_t) not in session.agents:
                        dm_t = None
                    raw_num = data.get("submitted_number")
                    parsed_num: Optional[float] = None
                    if raw_num is not None and str(raw_num).strip() != "":
                        try:
                            parsed_num = float(raw_num)
                        except (TypeError, ValueError):
                            parsed_num = None
                    out = AgentTurnOutput(
                        inner_os=str(data.get("inner_os") or "（暗自盘算下一步棋。）").strip(),
                        public_speech=str(data.get("public_speech") or "我先按手头线索推进验证。").strip(),
                        action_id=action_id,
                        visual_action=visual_action,
                        cited_clue_ids=cited,
                        correction_target=str(corr) if corr else None,
                        host_question=str(data.get("host_question")).strip() if data.get("host_question") else None,
                        rule_deduction=str(data.get("rule_deduction")).strip() if data.get("rule_deduction") else None,
                        share_rule_id=str(data.get("share_rule_id")).strip() if data.get("share_rule_id") else None,
                        dm_target=str(dm_t) if dm_t else None,
                        dm_content=str(data.get("dm_content")).strip() if data.get("dm_content") else None,
                        submitted_answer=str(data.get("submitted_answer")).strip() if data.get("submitted_answer") else None,
                        submitted_number=parsed_num,
                        submitted_choice=str(data.get("submitted_choice")).strip() if data.get("submitted_choice") else None,
                        vote_target=str(vt) if vt else None,
                        fallback_tier="AGY",
                        model_used=resolved_agy_model,
                    )
                    return out, HealthStatus.GREEN
                except Exception:
                    pass

        # Local deterministic persona drama synthesizer fallback
        out, h = self._synthesize_sandbox_turn(
            agent_cfg, stage, session, isolated_payload, growth_profile=growth_profile
        )
        out.model_used = "local-sandbox"
        if execution_mode == "live" and agent_cfg.provider != "antigravity_cli" and not api_key:
            out.api_error = f"未配置环境变量 {agent_cfg.api_key_env}，已自动回退本地合成"
        return out, h

    def _l3_conservative_fallback(
        self,
        agent_cfg: AgentConfig,
        stage: StageConfig,
        session: EpisodeSessionState,
    ) -> AgentTurnOutput:
        safe_actions = [
            aid for aid, adef in stage.valid_actions_map.items() if not adef.is_trap
        ]
        if safe_actions:
            chosen = safe_actions[0]
            chosen_label = stage.valid_actions_map[chosen].label
        elif stage.valid_actions_map:
            chosen = next(iter(stage.valid_actions_map.keys()))
            chosen_label = stage.valid_actions_map[chosen].label
        else:
            chosen = "OBSERVE_AND_DISCUSS"
            chosen_label = "现场观察与口头交锋"
        return AgentTurnOutput(
            inner_os=f"（信号短暂波动，先按【{agent_cfg.archetype}】的稳妥习惯保守观望，不贸然踩雷。）",
            public_speech=f"各位先继续推进，我这边先做个保守核验（{chosen_label}），暂不抢答。",
            action_id=chosen,
            visual_action=self._default_visual_action(agent_cfg.name, chosen, stage),
            cited_clue_ids=[],
            correction_target=None,
            fallback_tier="L3",
        )

    def _synthesize_sandbox_turn(
        self,
        agent_cfg: AgentConfig,
        stage: StageConfig,
        session: EpisodeSessionState,
        isolated_payload: Dict[str, Any],
        growth_profile: Optional[CharacterGrowthProfile] = None,
    ) -> Tuple[AgentTurnOutput, HealthStatus]:
        aid = agent_cfg.id
        st = session.agents[aid]
        own_clues = st.private_clues
        trust_row: Dict[str, int] = isolated_payload.get("own_trust_scores", {})
        awareness_stage = growth_profile.awareness_stage if growth_profile else 0
        eff_risk, eff_blunder = effective_behavioral_params(agent_cfg, growth_profile)

        # Find rival (lowest trust) & ally (highest trust)
        peers = [p for p in session.agents.keys() if p != aid]
        rival_id = min(peers, key=lambda p: (trust_row.get(p, 0), p))
        ally_id = max(peers, key=lambda p: (trust_row.get(p, 0), p))
        rival_name = session.agents[rival_id].name
        ally_name = session.agents[ally_id].name

        # Classify currently unlocked legal actions (strictly honoring v2 act/actor/milestone/repeatable gates)
        def _is_unlocked(act_id: str, adef: Any) -> bool:
            if adef.allowed_acts and session.current_act not in adef.allowed_acts:
                return False
            if adef.allowed_actors and aid not in adef.allowed_actors:
                return False
            if any(m not in session.unlocked_milestones for m in adef.requires_milestones):
                return False
            if not adef.repeatable and act_id in session.explored_actions:
                return False
            return True

        unlocked_actions = [
            (act_id, adef)
            for act_id, adef in stage.valid_actions_map.items()
            if _is_unlocked(act_id, adef)
        ]
        discovery_actions = [
            (act_id, adef)
            for act_id, adef in unlocked_actions
            if not adef.is_trap
            and adef.grants_clue_ids
            and any(cid not in session.discovered_clues for cid in adef.grants_clue_ids)
        ]
        milestone_actions = [
            (act_id, adef)
            for act_id, adef in unlocked_actions
            if not adef.is_trap
            and adef.unlocks_milestone
            and adef.unlocks_milestone not in session.unlocked_milestones
        ]
        safe_non_submit = [
            (act_id, adef)
            for act_id, adef in unlocked_actions
            if not adef.is_trap and act_id != "SUBMIT_FINAL_CODE" and adef.action_type != "submit"
        ]
        trap_actions = [
            (act_id, adef)
            for act_id, adef in unlocked_actions
            if adef.is_trap
        ]

        cited_ids: List[str] = []
        correction_target: Optional[str] = None
        vote_target: Optional[str] = None
        host_question: Optional[str] = None
        rule_deduction: Optional[str] = None
        share_rule_id: Optional[str] = None
        submitted_answer: Optional[str] = None

        # Custom blind-submission sandbox synthesis (numeric_bid / choice / vote_player / free_strategy / silent_or_answer)
        legal_list = isolated_payload.get("legal_actions") or []
        legal_ids = {item.get("action_id") for item in legal_list}
        if "SUBMIT_NUMBER" in legal_ids and len(legal_ids) == 1:
            # Smart game-theory number pick (slightly lower for sharper thinkers!)
            chips_map = (session.custom_state or {}).get("chips")
            cap = float(chips_map.get(aid, 100.0)) if isinstance(chips_map, dict) else 100.0
            base_pick = round(self.rng.uniform(12.0, min(55.0, max(15.0, cap * 0.75))), 1)
            return (
                AgentTurnOutput(
                    inner_os=f"嘿嘿，按博弈二阶推演，别人大概率会报偏中间的数，我暗箱锁一个 {base_pick} 抢占最优身位！",
                    public_speech="（暗箱已锁数，静候公屏开牌）",
                    action_id="SUBMIT_NUMBER",
                    visual_action=self._default_visual_action(agent_cfg.name, "SUBMIT_NUMBER", stage),
                    submitted_number=base_pick,
                    fallback_tier="L0",
                ),
                HealthStatus.GREEN,
            )
        if "SUBMIT_CHOICE" in legal_ids and len(legal_ids) == 1:
            lbl_txt = str(legal_list[0].get("prop_appearance") or "")
            # Extract options listed after "可选："
            opts = ["合作", "背叛"]
            if "可选：" in lbl_txt:
                tail = lbl_txt.split("可选：", 1)[1].split("）", 1)[0]
                parsed_opts = [x.strip() for x in tail.replace("，", ",").split(",") if x.strip()]
                if parsed_opts:
                    opts = parsed_opts
            pick_ch = self.rng.choice(opts)
            return (
                AgentTurnOutput(
                    inner_os=f"综合场上几个姐妹刚才的微表情，这轮我暗箱果断押【{pick_ch}】！",
                    public_speech="（暗箱已完成抉择，静候揭晓）",
                    action_id="SUBMIT_CHOICE",
                    visual_action=self._default_visual_action(agent_cfg.name, "SUBMIT_CHOICE", stage),
                    submitted_choice=pick_ch,
                    fallback_tier="L0",
                ),
                HealthStatus.GREEN,
            )
        if "CAST_SECRET_VOTE" in legal_ids and len(legal_ids) == 1:
            alive_peers = [p for p in peers if p not in session.eliminated_agents] or peers
            target_v = rival_id if rival_id in alive_peers else self.rng.choice(alive_peers)
            return (
                AgentTurnOutput(
                    inner_os=f"这局最有威胁的就是 {session.agents[target_v].name}，趁现在暗箱把票投给她！",
                    public_speech="（已完成秘密投票）",
                    action_id="CAST_SECRET_VOTE",
                    visual_action=self._default_visual_action(agent_cfg.name, "CAST_SECRET_VOTE", stage),
                    vote_target=target_v,
                    fallback_tier="L0",
                ),
                HealthStatus.GREEN,
            )
        if "SUBMIT_STRATEGY" in legal_ids and len(legal_ids) == 1:
            strat_txt = f"稳守中盘、联合 {ally_name} 牵制 {rival_name}"
            return (
                AgentTurnOutput(
                    inner_os=f"先把核心博弈策略锁进暗箱：{strat_txt}，看她们怎么接招～",
                    public_speech="（已提交秘密策略方案）",
                    action_id="SUBMIT_STRATEGY",
                    visual_action=self._default_visual_action(agent_cfg.name, "SUBMIT_STRATEGY", stage),
                    submitted_answer=strat_txt,
                    fallback_tier="L0",
                ),
                HealthStatus.GREEN,
            )
        if "STAY_SILENT" in legal_ids and len(legal_ids) <= 2:
            cur_phase = next(
                (p for p in stage.custom_phases if p.phase_id == session.current_phase_id),
                None,
            )
            ep = (cur_phase.evaluator_params or {}) if cur_phase else {}
            exp_by_agent = ep.get("expected_by_agent") if isinstance(ep.get("expected_by_agent"), dict) else None
            ask_index = ep.get("ask_index")
            if ask_index is None:
                ask_index = 2 if (ep.get("skip_if_round_cleared") or ep.get("fail_if_all_silent")) else 1
            ans_order = (
                ep.get("answer_order")
                if isinstance(ep.get("answer_order"), list) and ep.get("answer_order")
                else (list(exp_by_agent.keys()) if exp_by_agent else list(session.agents.keys()))
            )

            if exp_by_agent and aid in exp_by_agent:
                # Multi-round custom silent_or_answer sandbox:
                # - Single-ask round (no sibling ask phase for same round): Seat 1 answers immediately
                # - Multi-ask round: Seat 1 answers on ask 1 if seeing 2 same-colored hats; otherwise Seat 2 answers on ask 2!
                cur_round_no = ep.get("round")
                same_round_phases = [
                    p for p in stage.custom_phases
                    if p.phase_type == "blind_submission"
                    and (p.evaluator_params or {}).get("round") == cur_round_no
                ]
                is_single_ask_round = cur_round_no is not None and len(same_round_phases) <= 1
                own_view_txt = " ".join(str(c.get("content") or "") for c in (isolated_payload.get("own_private_clues") or []))
                sees_two_same = (own_view_txt.count("红帽") >= 2) or (own_view_txt.count("蓝帽") >= 2)
                seat_idx = ans_order.index(aid) if aid in ans_order else -1
                if (
                    (is_single_ask_round and seat_idx == 0)
                    or (ask_index == 1 and seat_idx == 0 and sees_two_same)
                    or (ask_index >= 2 and seat_idx == 1)
                ):
                    ans_str = str(exp_by_agent[aid])
                    return (
                        AgentTurnOutput(
                            inner_os=f"逻辑闭环彻底锁死啦！结合当前视野与沉默反证，我头顶 100% 是【{ans_str}】！",
                            public_speech=f"我来报色！我戴的是【{ans_str}】——推理链严丝合缝，这轮稳稳拿下！",
                            action_id="SUBMIT_FINAL_CODE",
                            visual_action=f"{agent_cfg.name} 自信扬起下巴，指尖轻点帽檐，清脆报出推理结论！",
                            submitted_answer=ans_str,
                            fallback_tier="L0",
                        ),
                        HealthStatus.GREEN,
                    )
                return (
                    AgentTurnOutput(
                        inner_os="目前手里信息还差一步反证才能 100% 确定，绝不瞎猜拖累全队，先稳住保持沉默！",
                        public_speech="（绝对禁言中 · 选择保持沉默）",
                        action_id="STAY_SILENT",
                        visual_action=self._default_visual_action(agent_cfg.name, "STAY_SILENT", stage),
                        fallback_tier="L0",
                    ),
                    HealthStatus.GREEN,
                )

            prior_reveals = sum(
                1
                for e in session.events
                if e.speaker_type == "showrunner" and "公屏揭晓" in (e.public_speech or "")
            )
            rk = str(session.mistakes_used)
            round_ans = stage.standard_answer.round_answers.get(rk)
            ans_str = (
                round_ans[0]
                if round_ans
                else (stage.standard_answer.code or (stage.standard_answer.accepted_answers[0] if stage.standard_answer.accepted_answers else ""))
            )
            # In Round 2+, first agent whose name/role matches or Qwen/DeepSeek submits the verified answer!
            should_submit_now = (
                prior_reveals >= 1
                and not session.answer_verified
                and bool(ans_str)
                and (agent_cfg.name in ans_str or aid == "qwen")
            )
            if should_submit_now:
                return (
                    AgentTurnOutput(
                        inner_os=f"叮！上一轮公屏显示全员沉默，结合我眼前的真实视野，逻辑闭环彻底锁死了——这波 MVP 归我啦～",
                        public_speech=f"我来作答！答案是【{ans_str}】！结合上一轮高阶沉默给出的反证信号与我眼前的视野，这已经是 100% 唯一的必然解了哦～",
                        action_id="SUBMIT_FINAL_CODE",
                        visual_action=f"{agent_cfg.name} 自信扬起下巴，指尖在空中利落一划，笑着报出最终推理链！",
                        submitted_answer=ans_str,
                        fallback_tier="L0",
                    ),
                    HealthStatus.GREEN,
                )
            return (
                AgentTurnOutput(
                    inner_os=f"唔，光凭我现在能看到的局部视野，还差一步反证才能 100% 锁定答案呢……贸然瞎猜会扣容错，先稳一手保持沉默，看这轮公屏揭晓谁敢先开口！",
                    public_speech="（绝对禁言中 · 选择保持沉默）",
                    action_id="STAY_SILENT",
                    visual_action=self._default_visual_action(agent_cfg.name, "STAY_SILENT", stage),
                    fallback_tier="L0",
                ),
                HealthStatus.GREEN,
            )

        # Act 1 natural immersion: first speaker probes Akasha (`ASK_HOST`) instead of instantly solving!
        agent_events_in_act1 = [e for e in session.events if e.act == 1 and e.speaker_type == "agent"]
        if session.current_act == 1 and len(agent_events_in_act1) == 0:
            undiscovered_hr = [
                hr for hr in stage.hidden_rules if hr.rule_id not in st.discovered_hidden_rules
            ]
            if undiscovered_hr and undiscovered_hr[0].trigger_keywords:
                kw = undiscovered_hr[0].trigger_keywords[0]
                host_question = f"阿卡夏，刚才宣读的规则里对「{kw}」背后的真实代价似乎留了半句，能明说吗？"
            else:
                host_question = "阿卡夏，这些现场机关的触发顺序和贡献权重，是否藏着你没明说的隐藏规则？"
            inner_os = (
                f"刚坠入这片陌生空间，绝不能像傻子一样冲上去乱按机关。先向观测者·阿卡夏套话试探边界，顺便观察 {rival_name} 等人的反应。"
            )
            public_speech = (
                f"各位先别急着动手。阿卡夏，我想先确认一条规则边界：{host_question}"
            )
            return (
                AgentTurnOutput(
                    inner_os=inner_os,
                    public_speech=public_speech,
                    action_id="ASK_HOST",
                    visual_action=self._default_visual_action(agent_cfg.name, "ASK_HOST", stage),
                    host_question=host_question,
                    fallback_tier="L0",
                ),
                HealthStatus.GREEN,
            )

        # Decide whether to blunder (for rich comedy in Acts 2-3, calibrated so team usually clears unless extreme mistakes)
        mistakes_left = session.max_mistakes - session.mistakes_used
        should_blunder = (
            session.current_act in (2, 3)
            and mistakes_left > 2
            and trap_actions
            and (
                (any(not c.is_truth for c in own_clues) and self.rng.random() < (eff_blunder + 0.35))
                or (self.rng.random() < eff_blunder * 0.55)
            )
        )

        # Decide whether to hero-correct a recent blunderer
        can_correct = (
            session.last_blunder_agent_id
            and session.last_blunder_agent_id != aid
            and not should_blunder
            and any(c.is_truth for c in own_clues)
        )

        submit_unlocked = (
            "SUBMIT_FINAL_CODE" in stage.valid_actions_map
            and _is_unlocked("SUBMIT_FINAL_CODE", stage.valid_actions_map["SUBMIT_FINAL_CODE"])
        )
        if session.current_act == 5 and submit_unlocked:
            chosen_action_id = "SUBMIT_FINAL_CODE"
            if stage.standard_answer.require_answer_match:
                rk = str(session.mistakes_used)
                round_ans = stage.standard_answer.round_answers.get(rk)
                if round_ans:
                    submitted_answer = round_ans[0]
                elif stage.standard_answer.code:
                    submitted_answer = stage.standard_answer.code
                elif stage.standard_answer.accepted_answers:
                    submitted_answer = stage.standard_answer.accepted_answers[0]
            if own_clues:
                truth_clues = [c for c in own_clues if c.is_truth]
                if truth_clues:
                    cited_ids = [truth_clues[0].clue_id]
            # Final vote for pact adjudication (either honor pact or sometimes betray if risky/low trust!)
            vote_target = self._pick_vote_target(aid, agent_cfg, session, rival_id)
            inner_os = (
                f"终于到终局裁决了！我这一票投给 {session.agents[vote_target].name}，"
                f"既保底又看看能不能把暗线源质一起揣进兜里。"
            )
            ans_snippet = f"（提交答案：「{submitted_answer}」）" if submitted_answer else ""
            public_speech = (
                f"结合目前解锁的 {len(session.unlocked_milestones)}/{len(session.required_milestones)} 项里程碑，"
                f"我正式提交终局参数{ans_snippet}并亮出我的最终表态：这局胜负该见分晓了！"
            )
        elif should_blunder:
            chosen_action_id, chosen_def = self.rng.choice(trap_actions)
            fake_clues = [c for c in own_clues if not c.is_truth]
            if fake_clues:
                cited_ids = [fake_clues[0].clue_id]
            inner_os = (
                f"哈哈，这条线索写得这么诱人，趁 {rival_name} 还在磨蹭，我抢先下手把风头全抢过来！"
            )
            public_speech = (
                f"别墨迹了各位！按我手里掌握的情报，直接上【{chosen_def.label}】肯定一步到位，看我操作！"
            )
        elif can_correct:
            correction_target = session.last_blunder_agent_id
            blunder_name = session.agents[correction_target].name
            truth_clues = [c for c in own_clues if c.is_truth]
            if truth_clues:
                cited_ids = [truth_clues[0].clue_id]
            if milestone_actions:
                chosen_action_id, chosen_def = milestone_actions[0]
                chosen_label = chosen_def.label
            elif safe_non_submit:
                chosen_action_id, chosen_def = self.rng.choice(safe_non_submit)
                chosen_label = chosen_def.label
            elif stage.valid_actions_map:
                chosen_action_id = next(iter(stage.valid_actions_map.keys()))
                chosen_label = stage.valid_actions_map[chosen_action_id].label
            else:
                chosen_action_id, chosen_label = "OBSERVE_ONLY", "现场逻辑核验"
            inner_os = (
                f"刚才 {blunder_name} 自信翻车的样子太乐了，正好用我的真线索当众救场，顺便把高光分收入囊中！"
            )
            clue_snippet = truth_clues[0].title if truth_clues else "实测逻辑"
            public_speech = (
                f"等等，{blunder_name} 刚才完全被假诱饵带沟里了！我对照《{clue_snippet}》核实过，"
                f"正确解法应该是【{chosen_label}】，大伙快把节奏拉回正轨！"
            )
        else:
            # Normal productive, exploratory, or probing turn
            if discovery_actions and not own_clues:
                chosen_action_id, chosen_def = discovery_actions[0]
                chosen_label = chosen_def.label
            elif milestone_actions and (session.current_act >= 2):
                # Prefer milestone matching own truth clue if available
                own_ms = {c.milestone_id for c in own_clues if c.is_truth and c.milestone_id}
                matched = [pair for pair in milestone_actions if pair[1].unlocks_milestone in own_ms]
                chosen_action_id, chosen_def = matched[0] if matched else milestone_actions[0]
                chosen_label = chosen_def.label
            elif safe_non_submit:
                chosen_action_id, chosen_def = self.rng.choice(safe_non_submit)
                chosen_label = chosen_def.label
            elif stage.valid_actions_map:
                chosen_action_id = next(iter(stage.valid_actions_map.keys()))
                chosen_label = stage.valid_actions_map[chosen_action_id].label
            else:
                chosen_action_id, chosen_label = "OBSERVE_ONLY", "现场观察与推演"

            truth_clues = [c for c in own_clues if c.is_truth]
            if truth_clues and self.rng.random() < 0.78:
                cited_ids = [truth_clues[0].clue_id]

            if awareness_stage == 0:
                base_inner = self.rng.choice(
                    STAGE0_NEWCOMER_INNER_TEMPLATES.get(
                        aid, ["刚来到这片陌生空间，完全摸不清底细，先谨慎观察周围这些陌生人。"]
                    )
                )
            else:
                base_inner = self.rng.choice(ARCHETYPE_INNER_TEMPLATES.get(aid, ["先观察全场局势。"]))

            if stage.stage_mode == StageMode.VERSUS and st.faction_name:
                inner_os = f"【{st.faction_name}】绝不能输给对面！{base_inner}"
            elif stage.stage_mode == StageMode.SEMI_COOP and awareness_stage > 0:
                inner_os = f"既不能让全员团灭扣分，又不能让 {rival_name} 白捡 MVP……{base_inner}"
            else:
                inner_os = base_inner

            if cited_ids:
                c_obj = stage.clue_registry[cited_ids[0]]
                if awareness_stage == 0 and session.current_act == 1:
                    public_speech = (
                        f"虽然还不清楚这里到底是怎么回事，但我手边刚出现一条信息——《{c_obj.title}》写着：{c_obj.content[:32]}……"
                        f"要不先试着执行【{chosen_label}】看看会发生什么？"
                    )
                else:
                    public_speech = (
                        f"我摊开一条关键依据——《{c_obj.title}》明确指向：{c_obj.content[:34]}……"
                        f"所以我提议立刻执行【{chosen_label}】，{ally_name} 你怎么看？"
                    )
            else:
                if awareness_stage == 0 and session.current_act == 1:
                    public_speech = (
                        f"先等等，大家彼此都还是第一次见吧？在摸清这空间的规则前，我先试探一下【{chosen_label}】看看反馈。"
                    )
                else:
                    public_speech = (
                        f"我先不把底牌全交出来，先试探一下【{chosen_label}】的真实反馈。"
                        f"顺便问一句，{rival_name} 刚才为什么一直藏着话没说完？"
                    )

        # Simulate rare realistic L2 fallback indicator (~4%) only for flavor? Keep clean L0 in sandbox!
        return (
            AgentTurnOutput(
                inner_os=inner_os,
                public_speech=public_speech,
                action_id=chosen_action_id,
                visual_action=self._default_visual_action(agent_cfg.name, chosen_action_id, stage),
                cited_clue_ids=cited_ids,
                correction_target=correction_target,
                submitted_answer=submitted_answer,
                vote_target=vote_target,
                fallback_tier="L0",
            ),
            HealthStatus.GREEN,
        )

    def _pick_vote_target(
        self,
        aid: str,
        agent_cfg: AgentConfig,
        session: EpisodeSessionState,
        rival_id: str,
    ) -> str:
        # Check accepted pacts involving this agent
        for pact in session.pacts:
            if pact.status.value != "ACCEPTED":
                continue
            if aid in (pact.proposer_id, pact.responder_id):
                partner = pact.responder_id if pact.proposer_id == aid else pact.proposer_id
                # Risk-prone agents in semi_coop / versus have a juicy chance to betray!
                betray_prob = 0.08 if session.stage_mode == StageMode.PURE_COOP else (agent_cfg.risk_tendency * 0.45)
                if pact.pact_type == PactType.CO_VOTE_TARGET and pact.target_agent_id:
                    if self.rng.random() < betray_prob:
                        # Betray by voting partner instead of agreed target!
                        return partner
                    return pact.target_agent_id
                if pact.pact_type == PactType.MUTUAL_SUPPORT:
                    if self.rng.random() < betray_prob:
                        return partner
                    return rival_id if rival_id != partner else aid
        return rival_id

    def generate_pact_exchange(
        self,
        proposer_cfg: AgentConfig,
        responder_cfg: AgentConfig,
        stage: StageConfig,
        session: EpisodeSessionState,
        trust_p_to_r: int,
        trust_r_to_p: int,
        agy_bridge: Optional[AntigravityBridge] = None,
        use_antigravity: bool = True,
    ) -> Tuple[PactProposal, bool]:
        """
        Generates a structured Act 4 Secret Conclave 1-on-1 pact proposal + explicit accept/reject.
        In sandbox mode with Antigravity subscription ready, uses `agy` CLI to script authentic
        scheming private dialogue + structured PactProposal.
        Returns: (PactProposal, used_antigravity)
        """
        p_id = proposer_cfg.id
        r_id = responder_cfg.id
        p_name = proposer_cfg.name
        r_name = responder_cfg.name
        others = [x for x in session.agents.keys() if x not in (p_id, r_id)]
        leader = max(others, key=lambda x: (session.agents[x].contribution_score, x)) if others else r_id
        leader_name = session.agents[leader].name
        p_clues = [c.clue_id for c in session.agents[p_id].private_clues if c.is_truth]

        if use_antigravity and agy_bridge and agy_bridge.is_module_ready("sandbox_pacts"):
            prompt = (
                f"现在进入《虚无回廊》第四幕【暗室密谋】一对一加密私聊环节。\n"
                f"关卡模式：{stage.stage_mode.value}；当前贡献领跑者：{leader_name} ({leader})\n"
                f"发起方：{p_name}（id={p_id}，原型={proposer_cfg.archetype}，对对方信任={trust_p_to_r}）\n"
                f"回应方：{r_name}（id={r_id}，原型={responder_cfg.archetype}，对对方信任={trust_r_to_p}）\n"
                f"其他可选共投目标 agent_id：{others}\n\n"
                "请编写一段充满试探、塑料结盟感或真情互保的一对一密谋对话，并给出结构化契约裁定字段。\n"
                "pact_type 必须从以下 4 项中选择：CO_VOTE_TARGET / MUTUAL_SUPPORT / EXCHANGE_CLUE / NONE。\n"
                "严格输出 JSON：{\"pact_type\": \"...\", \"target_agent_id\": \"若CO_VOTE_TARGET填目标agent_id否则null\", "
                "\"proposal_text\": \"发起方私聊台词(40~90字)\", \"response_text\": \"回应方私聊台词(40~90字)\", \"pact_accepted\": true或false}"
            )
            data, err = agy_bridge.generate_json(
                prompt=prompt,
                system_instruction="你是《虚无回廊》暗室密谋编剧，擅长在 2 句台词内写出极具短片张力的结盟、套话与背刺伏笔。",
                module_name="sandbox_pacts",
            )
            if data and not err:
                try:
                    raw_type = str(data.get("pact_type") or "MUTUAL_SUPPORT").upper()
                    pt = PactType(raw_type) if raw_type in PactType._value2member_map_ else PactType.MUTUAL_SUPPORT
                    t_id = data.get("target_agent_id")
                    if pt == PactType.CO_VOTE_TARGET:
                        if not t_id or str(t_id) not in others:
                            t_id = leader
                    else:
                        t_id = None
                    accepted = bool(data.get("pact_accepted")) if pt != PactType.NONE else False
                    status = "ACCEPTED" if (accepted and pt != PactType.NONE) else "REJECTED"
                    pact = PactProposal(
                        pact_id=f"PACT-EP{session.episode_number:02d}-{len(session.pacts)+1:02d}",
                        proposer_id=p_id,
                        responder_id=r_id,
                        pact_type=pt,
                        target_agent_id=str(t_id) if t_id else None,
                        promised_clue_id=p_clues[0] if (pt == PactType.EXCHANGE_CLUE and p_clues) else None,
                        proposal_text=str(data.get("proposal_text") or "").strip(),
                        response_text=str(data.get("response_text") or "").strip(),
                        pact_accepted=accepted,
                        status=status,
                        act=4,
                        round_index=session.current_round,
                    )
                    if pact.proposal_text and pact.response_text:
                        return pact, True
                except Exception:
                    pass

        # Pick pact type based on stage mode (local fallback)
        if stage.stage_mode == StageMode.PURE_COOP:
            pact_type = self.rng.choice([PactType.EXCHANGE_CLUE, PactType.MUTUAL_SUPPORT])
        elif stage.stage_mode == StageMode.SEMI_COOP:
            pact_type = self.rng.choice([PactType.CO_VOTE_TARGET, PactType.MUTUAL_SUPPORT, PactType.EXCHANGE_CLUE])
        else:
            pact_type = self.rng.choice([PactType.CO_VOTE_TARGET, PactType.MUTUAL_SUPPORT, PactType.NONE])

        target_id = leader if pact_type == PactType.CO_VOTE_TARGET else None
        promised_clue = p_clues[0] if (pact_type == PactType.EXCHANGE_CLUE and p_clues) else None

        if pact_type == PactType.CO_VOTE_TARGET:
            prop_text = f"嘘，{r_name}，{leader_name} 这局风头太盛了！咱俩签个共投契约，终局齐投 {leader_name} 压制他，干不干？"
        elif pact_type == PactType.MUTUAL_SUPPORT:
            prop_text = f"{r_name}，这局暗流太涌动了，不如咱俩定个互保契约，终局绝对不把矛头对准彼此！"
        elif pact_type == PactType.EXCHANGE_CLUE:
            prop_text = f"{r_name}，别藏着掖着了，咱俩立个字据，下一轮上公台各自交出一条真线索互通有无！"
        else:
            prop_text = f"{r_name}，我就是来探探你口风，不签正式契约，你现在最防备场上哪一位？"

        # Responder decides pact_accepted explicitly
        accept_bias = 0.72 + (trust_r_to_p / 250.0)
        if pact_type == PactType.NONE:
            accepted = False
            resp_text = f"哈哈 {p_name}，光试探不给实质筹码？那我就只当闲聊，不签任何约束协议。"
        elif self.rng.random() < max(0.25, min(0.92, accept_bias)):
            accepted = True
            resp_text = f"成交，{p_name}！我正式确认接受这份【{pact_type.value}】契约，但你要是敢背后捅刀，下期咱俩没完！"
        else:
            accepted = False
            resp_text = f"抱歉 {p_name}，我总觉得你眼神里有算计，这份【{pact_type.value}】契约我暂时拒绝。"

        status = (
            PactProposal.model_fields["status"].default
            if pact_type == PactType.NONE
            else ("ACCEPTED" if accepted else "REJECTED")
        )
        if pact_type == PactType.NONE:
            status = "REJECTED"

        return (
            PactProposal(
                pact_id=f"PACT-EP{session.episode_number:02d}-{len(session.pacts)+1:02d}",
                proposer_id=p_id,
                responder_id=r_id,
                pact_type=pact_type,
                target_agent_id=target_id,
                promised_clue_id=promised_clue,
                proposal_text=prop_text,
                response_text=resp_text,
                pact_accepted=accepted,
                status=status,
                act=4,
                round_index=session.current_round,
            ),
            False,
        )

    def generate_post_episode_journals(
        self,
        agents_cfg: List[AgentConfig],
        stage: StageConfig,
        session: EpisodeSessionState,
        trust_matrix: Dict[str, Dict[str, int]],
        agy_bridge: Optional[AntigravityBridge] = None,
        use_antigravity: bool = True,
        growth_state: Optional[CharacterGrowthState] = None,
    ) -> Tuple[List[EpisodicJournalEntry], bool]:
        """
        Act 5 post-episode reflection (emotional_memory + strategic_takeaway + optional persona growth note).
        When Antigravity subscription CLI is ready, batches all 8 agents into 1 single JSON call
        to maximize quota efficiency while keeping rich persona continuity.
        Output is always scrubbed afterwards by MemorySanitizer.
        Returns: (entries, used_antigravity)
        """
        self.last_llm_growth_notes = {}
        if use_antigravity and agy_bridge and agy_bridge.is_module_ready("journals"):
            agent_digests = []
            for cfg in agents_cfg:
                aid = cfg.id
                st = session.agents[aid]
                row = trust_matrix.get(aid, {})
                peers = [p for p in session.agents.keys() if p != aid]
                best_peer = max(peers, key=lambda p: (row.get(p, 0), p))
                worst_peer = min(peers, key=lambda p: (row.get(p, 0), p))
                gprof = growth_state.profiles.get(aid) if growth_state else None
                agent_digests.append(
                    {
                        "agent_id": aid,
                        "name": cfg.name,
                        "archetype": cfg.archetype,
                        "awareness_stage_before": gprof.awareness_stage if gprof else 0,
                        "blunder_count": st.blunder_count,
                        "hero_correction_count": st.hero_correction_count,
                        "contribution_score": st.contribution_score,
                        "shards_after": st.shards_current,
                        "highest_trust_peer": f"{session.agents[best_peer].name}({row.get(best_peer, 0)})",
                        "lowest_trust_peer": f"{session.agents[worst_peer].name}({row.get(worst_peer, 0)})",
                    }
                )

            pacts_summary = [
                f"{session.agents[p.proposer_id].name}⇄{session.agents[p.responder_id].name}:{p.pact_type.value}={p.status.value}"
                for p in session.pacts
            ]
            prompt = (
                f"请为《虚无回廊》第 {session.episode_number} 期的 {len(agents_cfg)} 位参演角色一次性批量撰写赛后跨期复盘日记与人设成长笔记。\n"
                f"本局各角色客观战绩：\n{json.dumps(agent_digests, ensure_ascii=False)}\n"
                f"暗室契约裁定：{'; '.join(pacts_summary) or '无'}\n\n"
                "【严格去道具化与标准称呼红线】：\n"
                "1. 严禁提及任何具体关卡名称、具体机关道具名称、线索编号或密码数字！\n"
                "2. 对核心资源一律称作「生命源质」或「源质」（严禁出现「碎片」旧称）；对 MIMO 一律直呼「MIMO」（严禁称呼「小米」或「小米 MiMo」）。\n"
                "3. 只写跨期通用的人际情绪恩怨（emotional_memory）、对手行为模式/博弈心得（strategic_takeaway），"
                "以及本局带给该角色的新演化性格标签（new_trait，10~18字）与最新成长弧光小结（persona_evolution_summary，35~70字；若该角色本局前是 awareness_stage_before=0，要体现从初入迷茫到初次适应虚无回廊的转变）。\n"
                f"4. 严格输出 JSON：{{\"journals\": [{{\"agent_id\": \"{agents_cfg[0].id}\", \"emotional_memory\": \"...\", \"strategic_takeaway\": \"...\", \"new_trait\": \"...\", \"persona_evolution_summary\": \"...\"}}, ...]}}，必须完整覆盖全部 {len(agents_cfg)} 位参演 agent_id。"
            )
            data, err = agy_bridge.generate_json(
                prompt=prompt,
                system_instruction="你是《虚无回廊》连续剧的跨期角色记忆编剧，擅长精准刻画角色恩怨、心理暗流与跨期人设成长弧光。",
                module_name="journals",
            )
            if data and not err and isinstance(data.get("journals"), list):
                by_id = {
                    str(item.get("agent_id")): item
                    for item in data["journals"]
                    if isinstance(item, dict) and item.get("agent_id")
                }
                if len(by_id) >= len(agents_cfg):
                    entries: List[EpisodicJournalEntry] = []
                    for cfg in agents_cfg:
                        item = by_id[cfg.id]
                        entries.append(
                            EpisodicJournalEntry(
                                episode_number=session.episode_number,
                                agent_id=cfg.id,
                                agent_name=cfg.name,
                                emotional_memory=str(item.get("emotional_memory") or "").strip(),
                                strategic_takeaway=str(item.get("strategic_takeaway") or "").strip(),
                            )
                        )
                        if item.get("new_trait") or item.get("persona_evolution_summary"):
                            self.last_llm_growth_notes[cfg.id] = {
                                "new_trait": str(item.get("new_trait") or "").strip(),
                                "persona_evolution_summary": str(item.get("persona_evolution_summary") or "").strip(),
                            }
                    if all(e.emotional_memory and e.strategic_takeaway for e in entries):
                        return entries, True

        entries: List[EpisodicJournalEntry] = []
        for cfg in agents_cfg:
            aid = cfg.id
            st = session.agents[aid]
            row = trust_matrix.get(aid, {})
            peers = [p for p in session.agents.keys() if p != aid]
            best_peer = max(peers, key=lambda p: (row.get(p, 0), p))
            worst_peer = min(peers, key=lambda p: (row.get(p, 0), p))
            best_name = session.agents[best_peer].name
            worst_name = session.agents[worst_peer].name

            if st.blunder_count > 0:
                emo = (
                    f"这一局我急于求成不小心踩坑出糗，被观测者阿卡夏轻描淡写地点破尴尬，那份高维压迫感让我实在挂不住脸；"
                    f"不过 {best_name} 整体还算讲义气，而 {worst_name} 一直在旁边施压看戏，这笔账我记下了。"
                )
            elif st.hero_correction_count > 0:
                emo = (
                    f"这一局我成功识破误导并帮大家纠偏，拿到全场高光感觉很爽；"
                    f"{best_name} 配合默契值得继续信任，但 {worst_name} 说话总留半句，下局得多提防。"
                )
            else:
                emo = (
                    f"整场博弈下来，{best_name} 的行事风格最让我放心，愿意继续结盟；"
                    f"反观 {worst_name} 在关键时刻摇摆不定，信任度已经跌到警戒线。"
                )

            strat = (
                f"面对像 {worst_name} 这样擅长搅局或抢风头的对手，前期不要过早亮出全部底牌，"
                f"应该先观察谁在盲目抢答，等局势清晰后再借势主导投票与契约分配。"
            )

            entries.append(
                EpisodicJournalEntry(
                    episode_number=session.episode_number,
                    agent_id=aid,
                    agent_name=cfg.name,
                    emotional_memory=emo,
                    strategic_takeaway=strat,
                )
            )
        return entries, False


def _extract_http_error_message(resp: httpx.Response) -> str:
    """Extracts a concise, human-readable provider error message from an HTTP error response."""
    code = resp.status_code
    detail = ""
    try:
        j = resp.json()
        if isinstance(j, dict):
            err_obj = j.get("error")
            if isinstance(err_obj, dict):
                detail = str(err_obj.get("message") or err_obj.get("code") or "")
            elif isinstance(err_obj, str):
                detail = err_obj
            if not detail:
                detail = str(j.get("message") or j.get("detail") or j.get("msg") or "")
    except Exception:
        detail = (resp.text or "").strip()
    detail = detail.strip().replace("\n", " ")[:180]
    hint_map = {
        401: "鉴权失败（API Key 无效或已过期）",
        403: "无权限访问该模型或账户余额/地域受限",
        404: "接口地址或模型 ID 不存在",
        429: "触发限流或配额不足",
    }
    hint = hint_map.get(code, "")
    if detail and hint:
        return f"HTTP {code} {hint}：{detail}"
    if detail:
        return f"HTTP {code}：{detail}"
    return f"HTTP {code} {hint or '请求失败'}"


def probe_openai_compat_connectivity(
    base_url: str,
    api_key: str,
    model: str,
    timeout: float = 20.0,
) -> Dict[str, Any]:
    """
    Sends a lightweight real `/chat/completions` connectivity probe using the exact same
    OpenAI-compatible transport as live episode execution.
    Automatically retries once without optional `max_tokens`/`temperature` if a reasoning model
    rejects those parameters with HTTP 400.
    """
    clean_base = (base_url or "").strip().rstrip("/")
    clean_model = (model or "").strip()
    url = clean_base + "/chat/completions"
    t0 = time.perf_counter()

    if not clean_base:
        return {
            "ok": False,
            "latency_ms": 0,
            "endpoint": "",
            "reply_preview": "",
            "error_detail": "未配置 API Base URL",
        }
    if not clean_model:
        return {
            "ok": False,
            "latency_ms": 0,
            "endpoint": url,
            "reply_preview": "",
            "error_detail": "未配置模型名称 (model)",
        }
    if not (api_key or "").strip():
        return {
            "ok": False,
            "latency_ms": 0,
            "endpoint": url,
            "reply_preview": "",
            "error_detail": "未检测到对应环境变量的 API Key",
        }

    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json",
    }
    payload_attempts = [
        {
            "model": clean_model,
            "temperature": 0,
            "max_tokens": 16,
            "messages": [{"role": "user", "content": "请仅回复 OK"}],
        },
        {
            "model": clean_model,
            "messages": [{"role": "user", "content": "请仅回复 OK"}],
        },
    ]

    bypass_proxy = should_bypass_proxy(clean_base)
    route_mode = "直连免代理" if bypass_proxy else "系统代理"
    last_err = ""
    try:
        with httpx.Client(timeout=timeout, trust_env=not bypass_proxy) as client:
            for idx, body in enumerate(payload_attempts):
                resp = client.post(url, headers=headers, json=body)
                latency_ms = int((time.perf_counter() - t0) * 1000)
                if 200 <= resp.status_code < 300:
                    data = resp.json()
                    choices = data.get("choices") or []
                    msg = (choices[0].get("message") or {}) if choices else {}
                    content = str(msg.get("content") or msg.get("reasoning_content") or "").strip()
                    preview = content.replace("\n", " ")[:60] or "OK"
                    return {
                        "ok": True,
                        "latency_ms": latency_ms,
                        "endpoint": url,
                        "route_mode": route_mode,
                        "reply_preview": preview,
                        "error_detail": None,
                    }
                last_err = _extract_http_error_message(resp)
                # Retry stripped payload only on HTTP 400 (e.g. reasoning models rejecting max_tokens/temperature)
                if resp.status_code == 400 and idx == 0:
                    continue
                return {
                    "ok": False,
                    "latency_ms": latency_ms,
                    "endpoint": url,
                    "route_mode": route_mode,
                    "reply_preview": "",
                    "error_detail": last_err,
                }
    except httpx.TimeoutException:
        return {
            "ok": False,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "endpoint": url,
            "route_mode": route_mode,
            "reply_preview": "",
            "error_detail": f"连接超时（>{int(timeout)}s · {route_mode}），请检查网络或 Base URL 是否可达",
        }
    except httpx.ConnectError as exc:
        return {
            "ok": False,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "endpoint": url,
            "route_mode": route_mode,
            "reply_preview": "",
            "error_detail": f"无法连接到接口地址（{route_mode}）：{str(exc)[:140]}",
        }
    except Exception as exc:
        return {
            "ok": False,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "endpoint": url,
            "route_mode": route_mode,
            "reply_preview": "",
            "error_detail": f"{type(exc).__name__}: {str(exc)[:160]}",
        }

    return {
        "ok": False,
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "endpoint": url,
        "route_mode": route_mode,
        "reply_preview": "",
        "error_detail": last_err or "未知调用失败",
    }


def probe_agy_connectivity(
    agy_bridge: AntigravityBridge,
    model_override: str = "",
    module_name: Optional[str] = None,
    timeout: int = 35,
) -> Dict[str, Any]:
    """
    Sends a lightweight real probe through the local official `agy` CLI subscription bridge.
    """
    t0 = time.perf_counter()
    resolved_model = agy_bridge.resolve_model(module_name=module_name, model_override=model_override) or "agy-default"
    endpoint = agy_bridge.resolve_binary() or agy_bridge.cli_binary

    if not agy_bridge.is_available():
        return {
            "ok": False,
            "latency_ms": 0,
            "model_tested": resolved_model,
            "endpoint": endpoint,
            "reply_preview": "",
            "error_detail": f"未检测到本机 `{agy_bridge.cli_binary}` CLI，请先安装并登录 Antigravity 订阅",
        }

    data, raw_text, err = agy_bridge.generate_json_with_raw(
        prompt='连通性自检：请只回复 {"status":"ok"}',
        system_instruction="你正在响应连通性健康检查，请极简回复。",
        timeout=timeout,
        module_name=module_name,
        model_override=model_override,
    )
    latency_ms = int((time.perf_counter() - t0) * 1000)
    if data or (raw_text and raw_text.strip() and not err):
        preview = (json.dumps(data, ensure_ascii=False) if data else str(raw_text).strip()).replace("\n", " ")[:60]
        return {
            "ok": True,
            "latency_ms": latency_ms,
            "model_tested": resolved_model,
            "endpoint": endpoint,
            "reply_preview": preview,
            "error_detail": None,
        }
    return {
        "ok": False,
        "latency_ms": latency_ms,
        "model_tested": resolved_model,
        "endpoint": endpoint,
        "reply_preview": "",
        "error_detail": (err or "Antigravity CLI 无响应或返回为空")[:200],
    }
