"""
Antigravity Usage Intelligence - Core Telemetry Collector & Engine
Extracts exact per-turn token metrics from Antigravity's internal SQLite conversation databases.
"""

import sys
import os
import re
import glob
import json
import sqlite3
import struct
import urllib.parse
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict

CACHE_VERSION = 3
GEMINI_HOME = os.path.join(os.path.expanduser("~"), ".gemini")
CACHE_FILE = os.path.join(GEMINI_HOME, "antigravity", "antigravity_stats_cache.json")
DYNAMIC_MODEL_MAP_FILE = os.path.join(GEMINI_HOME, "antigravity", "antigravity_model_map.json")

DATA_SOURCES = [
    {"name": "IDE", "root": os.path.join(GEMINI_HOME, "antigravity-ide")},
    {"name": "Core", "root": os.path.join(GEMINI_HOME, "antigravity")},
    {"name": "CLI", "root": os.path.join(GEMINI_HOME, "antigravity-cli")},
]

# Built-in Antigravity protobuf model enum map (MODEL_PLACEHOLDER_M<NNN> => 1000 + NNN, plus direct enums)
MODEL_MAP = {
    # Gemini 4 family
    1525: "Gemini 4 Hydrogen",
    1526: "Gemini 4 Hydrogen",
    1527: "Gemini 4 Hydrogen",
    1528: "Gemini 4 Hydrogen",
    1530: "Gemini 4 Hydrogen",
    1531: "Gemini 4 Hydrogen",
    1578: "Gemini 4 Hydrogen",
    1669: "Gemini 4 Hydrogen (Orchestrator)",
    1532: "Gemini 4 Neon",
    1533: "Gemini 4 Neon",
    1534: "Gemini 4 Neon",
    1535: "Gemini 4 Neon",
    1427: "Gemini 4 Carbon",
    1437: "Gemini 4 Carbon",
    1438: "Gemini 4 Carbon",
    1417: "Gemini 4 Argon",
    1418: "Gemini 4 Argon",
    1419: "Gemini 4 Argon",
    # Orchestrators
    1537: "Orchestrator (Neon)",
    1667: "Orchestrator (Carbon)",
    1681: "Orchestrator (Argon)",
    # Claude 5.5 & 4.x family
    1400: "Claude Opus 5.5",
    1401: "Claude Opus 5.5",
    1402: "Claude Opus 5.5",
    1403: "Claude Sonnet 5.5",
    1404: "Claude Sonnet 5.5",
    1405: "Claude Sonnet 5.5",
    # Gemini 3.x & Flash Lite family
    1318: "Gemini 3.8 Flash",
    1319: "Gemini 3.8 Flash",
    1320: "Gemini 3.8 Flash",
    1322: "Gemini 3.8 Flash",
    1301: "Gemini 3.7 Flash",
    1298: "Gemini 3.1 Pro",
    1198: "Gemini 3.5 Flash Lite",
    1196: "Gemini 3.6 Flash",
    1187: "Gemini 3.5 Flash",
    1132: "Gemini 3 Flash",
    1071: "Gemini 3.8 Flash",
    1072: "Gemini 3.7 Flash",
    1050: "Gemini 3.1 Flash Lite",
    1036: "Gemini 3.5 Flash",
    1035: "Gemini 3.6 Flash",
    1028: "Gemini Flash Lite",
    1026: "Gemini 3 Flash",
    1021: "Gemini 3.1 Flash Image",
    1020: "Gemini 3 Flash",
    1019: "Gemini Flash Lite",
    1018: "Gemini 3 Flash",
    1016: "Gemini Pro Agent",
    342: "Gemini 3.5 Flash Lite",
}

EFFORT_SUFFIX_RE = re.compile(r"\s*\((?:Low|Medium|High|XHigh)\)\s*$", re.IGNORECASE)

# Pricing per 1M tokens (reference baseline for cache savings calculation)
RATE_INPUT = 0.10
RATE_CACHE = 0.025
RATE_OUTPUT = 0.40

# Cap idle gaps between consecutive turns at 30 minutes when computing active duration
MAX_IDLE_GAP_SEC = 1800


def clean_model_label(label):
    if not label:
        return None
    cleaned = EFFORT_SUFFIX_RE.sub("", str(label).strip())
    return cleaned or None


def load_dynamic_model_map():
    if not os.path.exists(DYNAMIC_MODEL_MAP_FILE):
        return {}
    try:
        with open(DYNAMIC_MODEL_MAP_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
        out = {}
        for k, v in raw.items():
            try:
                mid = int(k)
                lbl = clean_model_label(v)
                if lbl:
                    out[mid] = lbl
            except Exception:
                pass
        return out
    except Exception:
        return {}


def normalize_model_name(raw):
    """Maps raw model identifier strings to clean display names."""
    if not raw:
        return None
    r = raw.lower().strip().rstrip("-")

    # Claude 5.5 & 4.x
    if "claude-opus-5-5" in r or "opus-5.5" in r or "opus-5-5" in r:
        return "Claude Opus 5.5"
    if "claude-sonnet-5-5" in r or "sonnet-5.5" in r or "sonnet-5-5" in r:
        return "Claude Sonnet 5.5"
    if "claude-sonnet-4-6" in r or "sonnet-4.6" in r or "sonnet-4-6" in r:
        return "Claude Sonnet 4.6"
    if "claude-opus-4-6" in r or "opus-4.6" in r or "opus-4-6" in r:
        return "Claude Opus 4.6"
    if "claude-haiku" in r or "haiku" in r:
        return "Claude Haiku 4.5"
    if "claude" in r and "opus" in r:
        return "Claude Opus 5.5"
    if "claude" in r and "sonnet" in r:
        return "Claude Sonnet 5.5"

    # Gemini 4.x & Orchestrators
    if "gemini-flash-worker" in r:
        return "Gemini 4 Hydrogen (Orchestrator)"
    if "orchestrator-argon" in r:
        return "Orchestrator (Argon)"
    if "orchestrator-neon" in r:
        return "Orchestrator (Neon)"
    if "orchestrator" in r:
        return "Orchestrator (Carbon)"
    if "gemini-4-hydrogen" in r:
        return "Gemini 4 Hydrogen"
    if "gemini-4-neon" in r:
        return "Gemini 4 Neon"
    if "gemini-4-carbon" in r:
        return "Gemini 4 Carbon"
    if "gemini-4-argon" in r:
        return "Gemini 4 Argon"

    # Gemini 3.x & Flash Lite
    if "3.8-flash" in r or "gemini-3.8" in r:
        return "Gemini 3.8 Flash"
    if "3.7-flash" in r or "gemini-3.7" in r:
        return "Gemini 3.7 Flash"
    if "3.6-flash" in r or "gemini-3.6" in r:
        return "Gemini 3.6 Flash"
    if "3.5-flash-lite" in r or "2.5-flash-lite" in r:
        return "Gemini 3.5 Flash Lite"
    if "3.5-flash" in r or "gemini-3.5" in r:
        return "Gemini 3.5 Flash"
    if "3.1-flash-lite" in r:
        return "Gemini 3.1 Flash Lite"
    if "3.1-flash-image" in r:
        return "Gemini 3.1 Flash Image"
    if "3.1-pro" in r:
        return "Gemini 3.1 Pro"
    if "3-flash" in r:
        return "Gemini 3 Flash"
    if "gpt-oss-120b" in r:
        return "GPT-OSS 120B"

    return None


def resolve_model_name(model_id, dynamic_map, raw_blob=None):
    if model_id in dynamic_map:
        return dynamic_map[model_id]
    if model_id in MODEL_MAP:
        return MODEL_MAP[model_id]
    if raw_blob:
        txt = raw_blob[:2048].decode("latin-1", errors="ignore")
        for m in re.findall(r"(?:gemini-[a-zA-Z0-9.\-]+|claude-[a-zA-Z0-9.\-]+|gpt-oss-[a-zA-Z0-9.\-]+)", txt):
            norm = normalize_model_name(m)
            if norm:
                return norm
    if model_id and model_id > 1000:
        return f"Model M{model_id - 1000}"
    if model_id:
        return f"Model #{model_id}"
    return "Gemini 4"


def parse_proto(data):
    """Fast protobuf wire format parser with boundary guards."""
    pos = 0
    fields = {}
    length_data = len(data)
    while pos < length_data:
        try:
            key = 0
            shift = 0
            while True:
                if pos >= length_data or shift > 64:
                    return fields
                b = data[pos]
                pos += 1
                key |= (b & 0x7F) << shift
                shift += 7
                if not (b & 0x80):
                    break
            field_num = key >> 3
            wire_type = key & 0x7
            if wire_type == 0:
                val = 0
                shift = 0
                while True:
                    if pos >= length_data or shift > 64:
                        return fields
                    b = data[pos]
                    pos += 1
                    val |= (b & 0x7F) << shift
                    shift += 7
                    if not (b & 0x80):
                        break
                fields.setdefault(field_num, []).append(("varint", val))
            elif wire_type == 1:
                if pos + 8 > length_data:
                    break
                val = struct.unpack("<Q", data[pos : pos + 8])[0]
                pos += 8
                fields.setdefault(field_num, []).append(("fixed64", val))
            elif wire_type == 2:
                length = 0
                shift = 0
                while True:
                    if pos >= length_data or shift > 64:
                        return fields
                    b = data[pos]
                    pos += 1
                    length |= (b & 0x7F) << shift
                    shift += 7
                    if not (b & 0x80):
                        break
                if length < 0 or pos + length > length_data:
                    break
                payload = data[pos : pos + length]
                pos += length
                fields.setdefault(field_num, []).append(("bytes", payload))
            elif wire_type == 5:
                if pos + 4 > length_data:
                    break
                val = struct.unpack("<I", data[pos : pos + 4])[0]
                pos += 4
                fields.setdefault(field_num, []).append(("fixed32", val))
            else:
                break
        except Exception:
            break
    return fields


def decode_first_varint(buf):
    """Decodes the first varint from a packed varint bytes field (top[2] -> step_idx)."""
    if isinstance(buf, int):
        return buf
    if not isinstance(buf, (bytes, bytearray)) or not buf:
        return None
    val = 0
    shift = 0
    for b in buf:
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val
        shift += 7
        if shift > 64:
            break
    return None


class _ReadonlyDB:
    def __init__(self, db_path):
        self.db_path = db_path
        self.con = None

    def __enter__(self):
        abs_db = os.path.abspath(self.db_path)
        db_uri = Path(abs_db).as_uri()
        try:
            self.con = sqlite3.connect(f"{db_uri}?mode=ro", uri=True, timeout=0.2)
            self.con.execute("PRAGMA busy_timeout = 150;")
            self.con.execute("PRAGMA query_only = ON;")
        except sqlite3.OperationalError:
            self.con = sqlite3.connect(f"{db_uri}?mode=ro&immutable=1", uri=True, timeout=0.2)
        return self.con

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.con is not None:
            self.con.close()


def open_readonly_db(db_path):
    return _ReadonlyDB(db_path)


def _extract_step_ts(blob):
    if not blob:
        return None
    try:
        s_proto = parse_proto(blob)
        if 1 in s_proto:
            for _, p in s_proto[1]:
                sub_time = parse_proto(p)
                if 1 in sub_time and sub_time[1]:
                    return sub_time[1][0][1]
    except Exception:
        pass
    return None


def _clean_workspace_uri(uri):
    if not uri:
        return "", ""
    unquoted = urllib.parse.unquote(str(uri).strip())
    path_str = re.sub(r"^file:///?", "", unquoted).rstrip("/\\")
    if re.match(r"^[A-Za-z]:$", path_str):
        return path_str, path_str
    folder = os.path.basename(path_str)
    return path_str, (folder or "")


def load_conversation_summaries(root_dir):
    """Reads authoritative titles, subagent lineage, and workspace URIs from conversation_summaries.db."""
    sum_db = os.path.join(root_dir, "conversation_summaries.db")
    if not os.path.exists(sum_db):
        return {}
    raw_rows = {}
    try:
        with open_readonly_db(sum_db) as con:
            rows = con.execute(
                "SELECT conversation_id, title, preview, workspace_uris, agent_name, parent_conversation_id "
                "FROM conversation_summaries"
            ).fetchall()
            for cid, title, preview, ws_uris, agent_name, parent_id in rows:
                raw_rows[cid] = {
                    "title": (title or "").strip(),
                    "preview": (preview or "").strip(),
                    "workspace_uris": ws_uris or "",
                    "agent_name": (agent_name or "").strip(),
                    "parent_id": (parent_id or "").strip(),
                }
    except Exception:
        return {}

    resolved = {}
    for cid, item in raw_rows.items():
        # Resolve workspace path & project folder
        ws_path, proj_name = "", ""
        if item["workspace_uris"]:
            try:
                uris = json.loads(item["workspace_uris"])
                if isinstance(uris, list) and uris:
                    ws_path, proj_name = _clean_workspace_uri(uris[0])
            except Exception:
                pass

        # Resolve display title (walk parent lineage for subagents / swarm workers)
        own_title = item["title"] or item["preview"]
        if own_title:
            own_title = " ".join(own_title.split())[:110]

        parent_id = item["parent_id"]
        agent_name = item["agent_name"]
        if not own_title and parent_id:
            root_title = ""
            curr = parent_id
            seen = {cid}
            for _ in range(6):
                if not curr or curr in seen or curr not in raw_rows:
                    break
                seen.add(curr)
                p_item = raw_rows[curr]
                if p_item["title"] or p_item["preview"]:
                    root_title = " ".join((p_item["title"] or p_item["preview"]).split())[:85]
                    if not p_item["parent_id"]:
                        break
                if not ws_path and p_item["workspace_uris"]:
                    try:
                        p_uris = json.loads(p_item["workspace_uris"])
                        if isinstance(p_uris, list) and p_uris:
                            ws_path, proj_name = _clean_workspace_uri(p_uris[0])
                    except Exception:
                        pass
                curr = p_item["parent_id"]
            tag = agent_name or "subagent"
            own_title = f"↳ [{tag}] {root_title}" if root_title else f"↳ [{tag}] {parent_id[:8]}"
        elif own_title and parent_id and agent_name:
            own_title = f"↳ [{agent_name}] {own_title}"

        resolved[cid] = {
            "title": own_title,
            "workspace_path": ws_path,
            "project": proj_name,
        }
    return resolved


def _iso_to_local_date(iso_str, fallback_date):
    if not iso_str:
        return fallback_date
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone()
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return fallback_date


def _clean_prompt_text(raw_p):
    if not raw_p:
        return ""
    # Strip large system wrapper blocks before stripping remaining XML-like tags
    cleaned = re.sub(r"<ADDITIONAL_METADATA>[\s\S]*?</ADDITIONAL_METADATA>", " ", raw_p)
    cleaned = re.sub(r"<CONTEXT_SUMMARY>[\s\S]*?</CONTEXT_SUMMARY>", " ", cleaned)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = " ".join(cleaned.split()).strip()
    return cleaned[:90]


def parse_session_db(
    db_path,
    surface="IDE",
    brain_dir=None,
    effective_mtime=None,
    prev_entry=None,
    summary_meta=None,
    dynamic_model_map=None,
):
    """Parses a single conversation SQLite database with exact per-turn timestamps & incremental cursors."""
    if not os.path.exists(db_path) or os.path.getsize(db_path) == 0:
        return None

    dynamic_model_map = dynamic_model_map or {}
    convo_id = os.path.splitext(os.path.basename(db_path))[0]
    can_increment = bool(
        prev_entry
        and prev_entry.get("_schema") == CACHE_VERSION
        and "_last_gen_idx" in prev_entry
        and prev_entry.get("surface") == surface
    )
    last_gen_idx = prev_entry["_last_gen_idx"] if can_increment else -1
    last_step_idx = prev_entry.get("_last_step_idx", -1) if can_increment else -1

    day_models = {}
    if can_increment:
        for d, mdict in prev_entry.get("day_models", {}).items():
            day_models[d] = {m: list(vals) for m, vals in mdict.items()}

    day_hours = {}
    if can_increment:
        for d, hdict in prev_entry.get("day_hours", {}).items():
            day_hours[d] = {h: list(vals) for h, vals in hdict.items()}

    day_duration = dict(prev_entry.get("day_duration", {})) if can_increment else {}
    recent_buckets = {}
    if can_increment:
        for b, mdict in prev_entry.get("recent_buckets", {}).items():
            recent_buckets[b] = {m: list(vals) for m, vals in mdict.items()}

    start_ts = prev_entry.get("_start_ts") if can_increment else None
    end_ts = prev_entry.get("_end_ts") if can_increment else None
    prev_turn_ts = prev_entry.get("_last_turn_ts") if can_increment else None
    max_gen_idx = last_gen_idx
    max_step_idx = last_step_idx

    project_name = prev_entry.get("project", "General") if can_increment else "General"
    workspace_path = prev_entry.get("workspace_path", "") if can_increment else ""

    try:
        with open_readonly_db(db_path) as con:
            cur = con.cursor()

            # 1. Read step timestamps (incremental when cached)
            step_ts_map = {}
            try:
                if can_increment and last_step_idx >= 0:
                    s_rows = cur.execute(
                        "SELECT idx, SUBSTR(metadata, 1, 64) FROM steps WHERE idx > ? AND metadata IS NOT NULL ORDER BY idx ASC",
                        (max(0, last_step_idx - 5),),
                    ).fetchall()
                else:
                    s_rows = cur.execute(
                        "SELECT idx, SUBSTR(metadata, 1, 64) FROM steps WHERE metadata IS NOT NULL ORDER BY idx ASC"
                    ).fetchall()
                for s_idx, mblob in s_rows:
                    if s_idx > max_step_idx:
                        max_step_idx = s_idx
                    ts = _extract_step_ts(mblob)
                    if ts:
                        step_ts_map[s_idx] = ts
                        if start_ts is None or ts < start_ts:
                            start_ts = ts
                        if end_ts is None or ts > end_ts:
                            end_ts = ts
            except Exception:
                pass

            fallback_ts = end_ts or start_ts or int(os.path.getmtime(db_path))

            # 2. Extract per-turn model & token usage from gen_metadata
            try:
                if can_increment:
                    g_rows = cur.execute(
                        "SELECT idx, data FROM gen_metadata WHERE idx > ? ORDER BY idx ASC",
                        (last_gen_idx,),
                    ).fetchall()
                else:
                    g_rows = cur.execute("SELECT idx, data FROM gen_metadata ORDER BY idx ASC").fetchall()

                sorted_step_keys = sorted(step_ts_map.keys()) if step_ts_map else []

                for g_idx, g_data in g_rows:
                    if g_idx > max_gen_idx:
                        max_gen_idx = g_idx
                    if not g_data:
                        continue
                    try:
                        top = parse_proto(g_data)
                        target_step_idx = None
                        if 2 in top and top[2]:
                            target_step_idx = decode_first_varint(top[2][0][1])

                        turn_ts = step_ts_map.get(target_step_idx) if target_step_idx is not None else None
                        if turn_ts is None and target_step_idx is not None and sorted_step_keys:
                            # Nearest preceding step timestamp
                            for k in reversed(sorted_step_keys):
                                if k <= target_step_idx:
                                    turn_ts = step_ts_map[k]
                                    break
                        if turn_ts is None:
                            turn_ts = prev_turn_ts or fallback_ts

                        if 1 not in top:
                            continue

                        for _, p1 in top[1]:
                            sub1 = parse_proto(p1)
                            if 4 not in sub1:
                                continue
                            for _, p4 in sub1[4]:
                                usage = parse_proto(p4)
                                model_id = usage.get(1, [(0, 0)])[0][1]
                                inp = usage.get(2, [(0, 0)])[0][1]
                                out = usage.get(3, [(0, 0)])[0][1]
                                cached = usage.get(5, [(0, 0)])[0][1]
                                # Protobuf field 9 = thinking_tokens, field 10 = response_text_tokens
                                thinking = min(out, usage.get(9, [(0, 0)])[0][1])
                                tok_total = inp + cached + out

                                # Skip aborted / in-flight 0-token placeholder generations
                                if tok_total == 0:
                                    continue

                                step_model = resolve_model_name(model_id, dynamic_model_map, g_data)
                                dt_obj = datetime.fromtimestamp(turn_ts)
                                day_str = dt_obj.strftime("%Y-%m-%d")
                                hr_str = str(dt_obj.hour)

                                m_bucket = day_models.setdefault(day_str, {}).setdefault(
                                    step_model, [0, 0, 0, 0, 0]
                                )
                                m_bucket[0] += 1
                                m_bucket[1] += inp
                                m_bucket[2] += cached
                                m_bucket[3] += out
                                m_bucket[4] += thinking

                                h_bucket = day_hours.setdefault(day_str, {}).setdefault(hr_str, [0, 0])
                                h_bucket[0] += 1
                                h_bucket[1] += tok_total

                                if prev_turn_ts is None:
                                    prev_turn_ts = turn_ts
                                elif turn_ts > prev_turn_ts:
                                    gap = min(turn_ts - prev_turn_ts, MAX_IDLE_GAP_SEC)
                                    day_duration[day_str] = day_duration.get(day_str, 0) + gap
                                    prev_turn_ts = turn_ts
                                if end_ts is None or turn_ts > end_ts:
                                    end_ts = turn_ts

                                b_key = str((turn_ts // 300) * 300)
                                rb = recent_buckets.setdefault(b_key, {}).setdefault(step_model, [0, 0])
                                rb[0] += 1
                                rb[1] += tok_total
                    except Exception:
                        pass
            except Exception:
                pass

            # 2.5 Fallback project extraction from trajectory_metadata_blob when not in summaries DB
            if (not summary_meta or not summary_meta.get("project")) and project_name == "General":
                try:
                    row = cur.execute("SELECT data FROM trajectory_metadata_blob").fetchone()
                    if row and row[0]:
                        text = row[0].decode("latin-1", errors="ignore")
                        m = re.search(r'file:///([^\x00-\x20\x7f-\xff"\'\]]+)', text)
                        if m:
                            ws_p, proj_n = _clean_workspace_uri("file:///" + m.group(1))
                            if ws_p:
                                workspace_path = ws_p
                            if proj_n:
                                project_name = proj_n
                except Exception:
                    pass
    except Exception as err:
        if can_increment and prev_entry:
            return prev_entry
        sys.stderr.write(f"Warning: could not read {db_path}: {err}\n")
        return None

    # Compute session totals from day_models
    total_turns = 0
    total_input = 0
    total_cached = 0
    total_output = 0
    total_thinking = 0
    model_totals = defaultdict(int)

    for mdict in day_models.values():
        for m_name, vals in mdict.items():
            total_turns += vals[0]
            total_input += vals[1]
            total_cached += vals[2]
            total_output += vals[3]
            total_thinking += vals[4]
            model_totals[m_name] += vals[1] + vals[2] + vals[3]

    if total_turns == 0:
        return None

    # Prune recent_buckets older than 6 hours to keep cache compact
    cutoff_keep = int(datetime.now().timestamp()) - 6 * 3600
    recent_buckets = {k: v for k, v in recent_buckets.items() if int(k) >= cutoff_keep}

    start_ts = start_ts or int(os.path.getmtime(db_path))
    end_ts = end_ts or start_ts
    session_date = datetime.fromtimestamp(end_ts).strftime("%Y-%m-%d")

    # 3. Read transcript tool calls and errors incrementally
    candidate_brains = [
        os.path.join(GEMINI_HOME, "antigravity-ide", "brain"),
        os.path.join(GEMINI_HOME, "antigravity", "brain"),
        os.path.join(GEMINI_HOME, "antigravity-cli", "brain"),
    ]
    if brain_dir and brain_dir not in candidate_brains:
        candidate_brains.insert(0, brain_dir)

    transcript_path = None
    for b_dir in candidate_brains:
        tp = os.path.join(b_dir, convo_id, ".system_generated", "logs", "transcript.jsonl")
        if os.path.exists(tp):
            transcript_path = tp
            break

    day_tools = {}
    if can_increment:
        for d, tdict in prev_entry.get("day_tools", {}).items():
            day_tools[d] = dict(tdict)
    day_tool_errors = dict(prev_entry.get("day_tool_errors", {})) if can_increment else {}
    first_prompt = prev_entry.get("_first_prompt", "") if can_increment else ""
    transcript_offset = prev_entry.get("_transcript_offset", 0) if can_increment else 0
    last_tp_step_idx = prev_entry.get("_last_tp_step_idx", -1) if can_increment else -1
    max_tp_step_idx = last_tp_step_idx
    has_summary_title = bool(summary_meta and summary_meta.get("title"))

    if transcript_path and os.path.exists(transcript_path):
        try:
            tp_size = os.path.getsize(transcript_path)
            if can_increment and last_tp_step_idx >= 0:
                if tp_size < transcript_offset:
                    seek_pos = max(0, tp_size - 524288)
                elif tp_size > transcript_offset:
                    seek_pos = max(0, transcript_offset - 65536)
                else:
                    seek_pos = tp_size
            else:
                day_tools = {}
                day_tool_errors = {}
                seek_pos = 0

            if seek_pos < tp_size:
                with open(transcript_path, "rb") as f:
                    f.seek(seek_pos)
                    if seek_pos > 0:
                        f.readline()  # discard partial line at seek boundary
                    for raw_line in f:
                        if not raw_line.endswith(b"\n"):
                            break
                        need_prompt = (not first_prompt) and (not has_summary_title) and (b'"USER_INPUT"' in raw_line)
                        need_tools = b'"tool_calls"' in raw_line
                        need_err = (b'"ERROR"' in raw_line) or (b'"ERROR_MESSAGE"' in raw_line)
                        if not (need_prompt or need_tools or need_err):
                            # Still track max step_index cheaply via regex on tail lines
                            m_idx = re.search(rb'"step_index"\s*:\s*(\d+)', raw_line[:96])
                            if m_idx:
                                s_i = int(m_idx.group(1))
                                if s_i > max_tp_step_idx:
                                    max_tp_step_idx = s_i
                            continue
                        try:
                            step = json.loads(raw_line.decode("utf-8", errors="ignore"))
                            s_i = step.get("step_index")
                            if isinstance(s_i, int):
                                if s_i <= last_tp_step_idx:
                                    continue
                                if s_i > max_tp_step_idx:
                                    max_tp_step_idx = s_i
                            stype = step.get("type", "")
                            status = step.get("status", "")
                            step_day = _iso_to_local_date(step.get("created_at", ""), session_date)
                            if stype == "USER_INPUT" and not first_prompt and not has_summary_title:
                                clean_p = _clean_prompt_text(step.get("content", ""))
                                if clean_p:
                                    first_prompt = clean_p
                            if "tool_calls" in step:
                                dt_map = day_tools.setdefault(step_day, {})
                                for tc in step["tool_calls"]:
                                    name = tc.get("name", tc.get("toolAction", "unknown"))
                                    dt_map[name] = dt_map.get(name, 0) + 1
                            if status == "ERROR" or stype == "ERROR_MESSAGE":
                                day_tool_errors[step_day] = day_tool_errors.get(step_day, 0) + 1
                        except Exception:
                            pass
                    transcript_offset = f.tell()
        except Exception:
            pass

    agg_tools = defaultdict(int)
    for tdict in day_tools.values():
        for tname, cnt in tdict.items():
            agg_tools[tname] += cnt
    total_tool_errors = sum(day_tool_errors.values())

    # Apply authoritative metadata from conversation_summaries.db when available
    if summary_meta:
        if summary_meta.get("project"):
            project_name = summary_meta["project"]
        if summary_meta.get("workspace_path"):
            workspace_path = summary_meta["workspace_path"]

    title = (
        (summary_meta.get("title") if summary_meta else "")
        or first_prompt
        or (prev_entry.get("title") if can_increment else "")
        or f"Session {convo_id[:8]}"
    )

    sorted_models = [m for m, _ in sorted(model_totals.items(), key=lambda kv: kv[1], reverse=True)]
    primary_model = sorted_models[0] if sorted_models else "Gemini 4"
    display_model = primary_model if len(sorted_models) <= 1 else f"{primary_model} (+{len(sorted_models) - 1})"

    active_duration = sum(day_duration.values())
    if active_duration == 0 and end_ts > start_ts:
        active_duration = min(end_ts - start_ts, MAX_IDLE_GAP_SEC)

    db_mtime = effective_mtime if effective_mtime is not None else os.path.getmtime(db_path)

    return {
        "_schema": CACHE_VERSION,
        "convo_id": convo_id,
        "mtime": db_mtime,
        "surface": surface,
        "_start_ts": start_ts,
        "_end_ts": end_ts,
        "_last_turn_ts": prev_turn_ts,
        "_last_gen_idx": max_gen_idx,
        "_last_step_idx": max_step_idx,
        "_last_tp_step_idx": max_tp_step_idx,
        "_transcript_offset": transcript_offset,
        "_first_prompt": first_prompt,
        "created_at": datetime.fromtimestamp(start_ts).strftime("%Y-%m-%d %H:%M:%S"),
        "date": session_date,
        "duration_sec": max(0, active_duration),
        "model": display_model,
        "models_used": sorted_models,
        "project": project_name,
        "workspace_path": workspace_path,
        "title": title,
        "turn_count": total_turns,
        "input_tokens": total_input,
        "cached_tokens": total_cached,
        "output_tokens": total_output,
        "thinking_tokens": total_thinking,
        "total_tokens": total_input + total_cached + total_output,
        "tool_counts": dict(agg_tools),
        "tool_errors": total_tool_errors,
        "day_models": day_models,
        "day_hours": day_hours,
        "day_duration": day_duration,
        "day_tools": day_tools,
        "day_tool_errors": day_tool_errors,
        "recent_buckets": recent_buckets,
    }


def sync_all_sessions(force=False):
    """Incremental sync across all Antigravity surfaces with schema-versioned atomic cache."""
    cache = {"version": CACHE_VERSION, "sessions": {}, "last_sync": 0}
    if not force and os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if loaded.get("version") == CACHE_VERSION:
                cache = loaded
        except Exception:
            pass

    cached_sessions = cache.get("sessions", {})
    dynamic_model_map = load_dynamic_model_map()
    updated = False
    found_any_source = False
    live_convo_ids = set()

    for src in DATA_SOURCES:
        root = src["root"]
        surface = src["name"]
        convos_dir = os.path.join(root, "conversations")
        brain_dir = os.path.join(root, "brain")
        if not os.path.exists(convos_dir):
            continue
        found_any_source = True

        summaries_map = load_conversation_summaries(root)
        db_files = glob.glob(os.path.join(convos_dir, "*.db"))

        for db_path in db_files:
            try:
                if not os.path.exists(db_path) or os.path.getsize(db_path) == 0:
                    continue
                convo_id = os.path.splitext(os.path.basename(db_path))[0]
                live_convo_ids.add(convo_id)
                wal_path = db_path + "-wal"
                mtime = max(
                    os.path.getmtime(db_path),
                    os.path.getmtime(wal_path) if os.path.exists(wal_path) else 0,
                )

                summary_meta = summaries_map.get(convo_id)
                cached_entry = cached_sessions.get(convo_id)

                if (
                    not force
                    and cached_entry
                    and cached_entry.get("_schema") == CACHE_VERSION
                    and cached_entry.get("mtime") == mtime
                    and cached_entry.get("surface") == surface
                ):
                    # Refresh lightweight metadata from conversation_summaries.db if updated
                    if summary_meta:
                        if summary_meta.get("title") and cached_entry.get("title") != summary_meta["title"]:
                            cached_entry["title"] = summary_meta["title"]
                            updated = True
                        if summary_meta.get("project") and cached_entry.get("project") != summary_meta["project"]:
                            cached_entry["project"] = summary_meta["project"]
                            updated = True
                        if summary_meta.get("workspace_path") and cached_entry.get("workspace_path") != summary_meta["workspace_path"]:
                            cached_entry["workspace_path"] = summary_meta["workspace_path"]
                            updated = True
                    continue

                session_info = parse_session_db(
                    db_path,
                    surface=surface,
                    brain_dir=brain_dir,
                    effective_mtime=mtime,
                    prev_entry=cached_entry if not force else None,
                    summary_meta=summary_meta,
                    dynamic_model_map=dynamic_model_map,
                )
                if session_info and session_info.get("turn_count", 0) > 0:
                    cached_sessions[convo_id] = session_info
                    updated = True
                elif convo_id in cached_sessions:
                    del cached_sessions[convo_id]
                    updated = True
            except Exception as e:
                sys.stderr.write(f"Warning: skipped {db_path}: {e}\n")

    # Remove deleted or 0-token sessions no longer on disk
    if found_any_source:
        stale_ids = [cid for cid in cached_sessions if cid not in live_convo_ids]
        for cid in stale_ids:
            del cached_sessions[cid]
            updated = True

    if updated or (not os.path.exists(CACHE_FILE) and found_any_source):
        cache["version"] = CACHE_VERSION
        cache["sessions"] = cached_sessions
        cache["last_sync"] = int(datetime.now().timestamp())
        tmp_file = f"{CACHE_FILE}.{os.getpid()}.tmp"
        try:
            os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(cache, f)
            os.replace(tmp_file, CACHE_FILE)
        except Exception as e:
            try:
                if os.path.exists(tmp_file):
                    os.remove(tmp_file)
            except Exception:
                pass
            sys.stderr.write(f"Warning: Cache write failed: {e}\n")

    return cached_sessions


def _slice_session_for_range(s, start_date=None, end_date=None):
    """Slices a session's exact per-day buckets to [start_date, end_date]."""
    day_models = s.get("day_models")
    if not day_models:
        # Backward compatibility for build_demo_sessions()
        s_date = s.get("date", "")
        if not s_date:
            return None
        if start_date and s_date < start_date:
            return None
        if end_date and s_date > end_date:
            return None
        m = s.get("model", "Gemini 4")
        return {
            "session": s,
            "date": s_date,
            "duration_sec": s.get("duration_sec", 0),
            "turns": s.get("turn_count", 0),
            "input": s.get("input_tokens", 0),
            "cached": s.get("cached_tokens", 0),
            "output": s.get("output_tokens", 0),
            "thinking": s.get("thinking_tokens", 0),
            "total": s.get("total_tokens", 0),
            "model_stats": {
                m: [
                    s.get("turn_count", 0),
                    s.get("input_tokens", 0),
                    s.get("cached_tokens", 0),
                    s.get("output_tokens", 0),
                    s.get("thinking_tokens", 0),
                ]
            },
            "day_breakdown": {
                s_date: [
                    s.get("turn_count", 0),
                    s.get("input_tokens", 0),
                    s.get("cached_tokens", 0),
                    s.get("output_tokens", 0),
                    s.get("thinking_tokens", 0),
                ]
            },
            "hour_breakdown": {},
            "tools": dict(s.get("tool_counts", {})),
            "tool_errors": s.get("tool_errors", 0),
        }

    matching_days = sorted(
        d
        for d in day_models.keys()
        if (not start_date or d >= start_date) and (not end_date or d <= end_date)
    )
    if not matching_days:
        return None

    turns = 0
    inp = 0
    cached = 0
    out = 0
    thinking = 0
    model_stats = {}
    day_breakdown = {}

    for d in matching_days:
        d_turns = d_in = d_cache = d_out = d_think = 0
        for m_name, vals in day_models[d].items():
            d_turns += vals[0]
            d_in += vals[1]
            d_cache += vals[2]
            d_out += vals[3]
            d_think += vals[4]
            ms = model_stats.setdefault(m_name, [0, 0, 0, 0, 0])
            for i in range(5):
                ms[i] += vals[i]
        if d_turns > 0:
            day_breakdown[d] = [d_turns, d_in, d_cache, d_out, d_think]
            turns += d_turns
            inp += d_in
            cached += d_cache
            out += d_out
            thinking += d_think

    if turns == 0:
        return None

    hour_breakdown = {}
    s_day_hours = s.get("day_hours", {})
    for d in matching_days:
        for h_str, h_vals in s_day_hours.get(d, {}).items():
            hb = hour_breakdown.setdefault(int(h_str), [0, 0])
            hb[0] += h_vals[0]
            hb[1] += h_vals[1]

    s_day_dur = s.get("day_duration", {})
    if start_date or end_date:
        dur = sum(s_day_dur.get(d, 0) for d in matching_days)
    else:
        dur = s.get("duration_sec", sum(s_day_dur.values()))

    s_day_tools = s.get("day_tools")
    s_day_errs = s.get("day_tool_errors")
    if s_day_tools is not None and (start_date or end_date):
        tools = defaultdict(int)
        tool_errors = 0
        for d in matching_days:
            for tname, cnt in s_day_tools.get(d, {}).items():
                tools[tname] += cnt
            tool_errors += (s_day_errs or {}).get(d, 0)
        tools = dict(tools)
    else:
        tools = dict(s.get("tool_counts", {}))
        tool_errors = s.get("tool_errors", 0)

    return {
        "session": s,
        "date": matching_days[-1],
        "duration_sec": dur,
        "turns": turns,
        "input": inp,
        "cached": cached,
        "output": out,
        "thinking": thinking,
        "total": inp + cached + out,
        "model_stats": model_stats,
        "day_breakdown": day_breakdown,
        "hour_breakdown": hour_breakdown,
        "tools": tools,
        "tool_errors": tool_errors,
    }


def generate_analytics(sessions, start_date=None, end_date=None):
    """Calculates exact per-turn time-range statistics, model shares, daily bars, and 5h rolling window."""
    sliced_list = []
    for s in sessions.values():
        sl = _slice_session_for_range(s, start_date, end_date)
        if sl:
            sliced_list.append(sl)

    total_input = sum(x["input"] for x in sliced_list)
    total_cached = sum(x["cached"] for x in sliced_list)
    total_output = sum(x["output"] for x in sliced_list)
    total_thinking = sum(x["thinking"] for x in sliced_list)
    total_tokens = total_input + total_cached + total_output
    total_turns = sum(x["turns"] for x in sliced_list)

    # Cost & Cache Savings Calculation
    est_spend = (total_input * RATE_INPUT + total_cached * RATE_CACHE + total_output * RATE_OUTPUT) / 1_000_000
    cost_without_cache = ((total_input + total_cached) * RATE_INPUT + total_output * RATE_OUTPUT) / 1_000_000
    dollars_saved = max(0.0, cost_without_cache - est_spend)
    savings_pct = (dollars_saved / cost_without_cache * 100) if cost_without_cache > 0 else 0.0

    # Daily aggregation (exact per-turn dates)
    daily = defaultdict(lambda: {"input": 0, "cached": 0, "output": 0, "thinking": 0, "total": 0, "sessions": 0, "turns": 0})
    for x in sliced_list:
        for d, vals in x["day_breakdown"].items():
            daily[d]["turns"] += vals[0]
            daily[d]["input"] += vals[1]
            daily[d]["cached"] += vals[2]
            daily[d]["output"] += vals[3]
            daily[d]["thinking"] += vals[4]
            daily[d]["total"] += vals[1] + vals[2] + vals[3]
            daily[d]["sessions"] += 1

    # Hourly Flow Distribution (24 hours, exact per-turn hours)
    hourly = [{"hour": h, "sessions": 0, "turns": 0, "tokens": 0} for h in range(24)]
    for x in sliced_list:
        if x["hour_breakdown"]:
            for hr, hvals in x["hour_breakdown"].items():
                if 0 <= hr < 24 and hvals[0] > 0:
                    hourly[hr]["sessions"] += 1
                    hourly[hr]["turns"] += hvals[0]
                    hourly[hr]["tokens"] += hvals[1]
        else:
            created_at = x["session"].get("created_at", "")
            if created_at and len(created_at) >= 13:
                try:
                    hr = int(created_at[11:13])
                    if 0 <= hr < 24:
                        hourly[hr]["sessions"] += 1
                        hourly[hr]["turns"] += x["turns"]
                        hourly[hr]["tokens"] += x["total"]
                except Exception:
                    pass

    # Full historical daily activity across ALL sessions (for heatmap & global streaks)
    all_daily = defaultdict(lambda: {"input": 0, "cached": 0, "output": 0, "thinking": 0, "total": 0, "sessions": 0, "turns": 0})
    for s in sessions.values():
        dm = s.get("day_models")
        if dm:
            for d, mdict in dm.items():
                d_turns = sum(v[0] for v in mdict.values())
                if d_turns <= 0:
                    continue
                d_in = sum(v[1] for v in mdict.values())
                d_cache = sum(v[2] for v in mdict.values())
                d_out = sum(v[3] for v in mdict.values())
                d_think = sum(v[4] for v in mdict.values())
                all_daily[d]["turns"] += d_turns
                all_daily[d]["input"] += d_in
                all_daily[d]["cached"] += d_cache
                all_daily[d]["output"] += d_out
                all_daily[d]["thinking"] += d_think
                all_daily[d]["total"] += d_in + d_cache + d_out
                all_daily[d]["sessions"] += 1
        elif s.get("date"):
            d = s["date"]
            all_daily[d]["input"] += s.get("input_tokens", 0)
            all_daily[d]["cached"] += s.get("cached_tokens", 0)
            all_daily[d]["output"] += s.get("output_tokens", 0)
            all_daily[d]["thinking"] += s.get("thinking_tokens", 0)
            all_daily[d]["total"] += s.get("total_tokens", 0)
            all_daily[d]["sessions"] += 1
            all_daily[d]["turns"] += s.get("turn_count", 0)

    # Streaks across active days in range (or all_daily if viewing today/all)
    dates_list = sorted(daily.keys())
    all_dates_list = sorted(all_daily.keys())
    current_streak = 0
    longest_streak = 0
    if all_dates_list:
        date_objs = [datetime.strptime(d, "%Y-%m-%d").date() for d in all_dates_list]
        temp_streak = 1
        longest_streak = 1
        for i in range(1, len(date_objs)):
            if (date_objs[i] - date_objs[i - 1]).days == 1:
                temp_streak += 1
                if temp_streak > longest_streak:
                    longest_streak = temp_streak
            else:
                temp_streak = 1
        today = datetime.now().date()
        date_set = set(date_objs)
        check = today if today in date_set else (today - timedelta(days=1) if (today - timedelta(days=1)) in date_set else None)
        if check:
            while check in date_set:
                current_streak += 1
                check -= timedelta(days=1)

    # Tool aggregation
    all_tools = defaultdict(int)
    total_tool_errors = 0
    for x in sliced_list:
        for t, c in x["tools"].items():
            all_tools[t] += c
        total_tool_errors += x["tool_errors"]

    total_calls = sum(all_tools.values())
    tool_success_rate = (max(0, total_calls - total_tool_errors) / total_calls * 100) if total_calls > 0 else 100.0

    # Exact per-turn Model breakdown
    models = defaultdict(lambda: {"input": 0, "cached": 0, "output": 0, "thinking": 0, "total": 0, "sessions": 0, "turns": 0})
    for x in sliced_list:
        for m_name, vals in x["model_stats"].items():
            if vals[0] <= 0:
                continue
            m_tot = vals[1] + vals[2] + vals[3]
            models[m_name]["turns"] += vals[0]
            models[m_name]["input"] += vals[1]
            models[m_name]["cached"] += vals[2]
            models[m_name]["output"] += vals[3]
            models[m_name]["thinking"] += vals[4]
            models[m_name]["total"] += m_tot
            models[m_name]["sessions"] += 1

    models_list = sorted(
        [
            {
                "name": k,
                "total": v["total"],
                "input": v["input"],
                "cached": v["cached"],
                "output": v["output"],
                "thinking": v["thinking"],
                "turns": v["turns"],
                "sessions": v["sessions"],
                "share_pct": round((v["total"] / total_tokens * 100) if total_tokens > 0 else 0, 1),
            }
            for k, v in models.items()
        ],
        key=lambda item: item["total"],
        reverse=True,
    )

    # Surface breakdown
    surfaces = defaultdict(lambda: {"total": 0, "sessions": 0, "input": 0, "cached": 0, "output": 0})
    for x in sliced_list:
        surf = x["session"].get("surface", "IDE")
        surfaces[surf]["total"] += x["total"]
        surfaces[surf]["sessions"] += 1
        surfaces[surf]["input"] += x["input"]
        surfaces[surf]["cached"] += x["cached"]
        surfaces[surf]["output"] += x["output"]

    # Rolling 5-Hour Quota & Activity Window (exact 5-minute turn buckets, NOT db_mtime)
    now_ts = int(datetime.now().timestamp())
    window_secs = 5 * 3600
    cutoff_5h = now_ts - window_secs
    ACTIVE_WINDOW_SEC = 180
    RECENT_WINDOW_SEC = 900

    window_tokens = 0
    window_turns = 0
    window_session_ids = set()
    oldest_5h_ts = None

    gemini_tokens = 0
    gemini_turns = 0
    gemini_session_ids = set()
    gemini_latest_model = None
    gemini_latest_ts = -1

    claude_tokens = 0
    claude_turns = 0
    claude_session_ids = set()
    claude_latest_model = None
    claude_latest_ts = -1

    latest_overall_model = None
    latest_overall_ts = -1

    for s in sessions.values():
        cid = s.get("convo_id", "")
        rb = s.get("recent_buckets")
        if rb:
            for b_str, mdict in rb.items():
                bts = int(b_str)
                if bts < cutoff_5h:
                    continue
                if oldest_5h_ts is None or bts < oldest_5h_ts:
                    oldest_5h_ts = bts
                for m_name, vals in mdict.items():
                    t_cnt, t_tok = vals[0], vals[1]
                    if t_cnt <= 0:
                        continue
                    window_turns += t_cnt
                    window_tokens += t_tok
                    window_session_ids.add(cid)
                    if bts >= latest_overall_ts:
                        latest_overall_ts = bts
                        latest_overall_model = m_name
                    if "claude" in m_name.lower():
                        claude_turns += t_cnt
                        claude_tokens += t_tok
                        claude_session_ids.add(cid)
                        if bts >= claude_latest_ts:
                            claude_latest_ts = bts
                            claude_latest_model = m_name
                    else:
                        gemini_turns += t_cnt
                        gemini_tokens += t_tok
                        gemini_session_ids.add(cid)
                        if bts >= gemini_latest_ts:
                            gemini_latest_ts = bts
                            gemini_latest_model = m_name
        elif s.get("mtime", 0) >= cutoff_5h and not s.get("day_models"):
            # Demo mode fallback
            bts = int(s.get("mtime", 0))
            oldest_5h_ts = bts if oldest_5h_ts is None else min(oldest_5h_ts, bts)
            m_name = s.get("model", "Gemini 4")
            t_cnt = s.get("turn_count", 0)
            t_tok = s.get("total_tokens", 0)
            window_turns += t_cnt
            window_tokens += t_tok
            window_session_ids.add(cid)
            if "claude" in m_name.lower():
                claude_turns += t_cnt
                claude_tokens += t_tok
                claude_session_ids.add(cid)
                claude_latest_model = claude_latest_model or m_name
            else:
                gemini_turns += t_cnt
                gemini_tokens += t_tok
                gemini_session_ids.add(cid)
                gemini_latest_model = gemini_latest_model or m_name

    def _session_last_ts(sess):
        return sess.get("_end_ts") or sess.get("mtime", 0)

    is_active = any(0 <= (now_ts - _session_last_ts(s)) < ACTIVE_WINDOW_SEC for s in sessions.values())
    is_recent = any(0 <= (now_ts - _session_last_ts(s)) < RECENT_WINDOW_SEC for s in sessions.values())

    if oldest_5h_ts is not None:
        secs_left = max(0, int((oldest_5h_ts + window_secs) - now_ts))
    else:
        secs_left = window_secs

    h_left = secs_left // 3600
    m_left = (secs_left % 3600) // 60
    reset_str = f"{h_left}h {m_left}m" if h_left > 0 else f"{m_left}m"

    GEMINI_LIMIT = 100_000_000
    CLAUDE_LIMIT = 15_000_000
    gemini_pct = min(100.0, round((gemini_tokens / GEMINI_LIMIT) * 100, 1))
    claude_pct = min(100.0, round((claude_tokens / CLAUDE_LIMIT) * 100, 1))

    fallback_top_model = models_list[0]["name"] if models_list else "Gemini 4 Hydrogen"
    quota_info = {
        "rolling_window_hours": 5,
        "window_tokens": window_tokens,
        "window_turns": window_turns,
        "window_sessions": len(window_session_ids),
        "seconds_to_reset": secs_left,
        "reset_countdown": reset_str,
        "is_active": is_active,
        "is_recent": is_recent,
        "active_model": latest_overall_model or fallback_top_model,
        "status": "High Usage" if window_tokens > 60_000_000 else ("Active Session" if is_active else ("Recent Activity" if is_recent else "Healthy")),
        "gemini": {
            "tokens": gemini_tokens,
            "turns": gemini_turns,
            "sessions": len(gemini_session_ids),
            "limit_tokens": GEMINI_LIMIT,
            "pct": gemini_pct,
            "active_model": gemini_latest_model or "Gemini 4 Hydrogen",
        },
        "claude": {
            "tokens": claude_tokens,
            "turns": claude_turns,
            "sessions": len(claude_session_ids),
            "limit_tokens": CLAUDE_LIMIT,
            "pct": claude_pct,
            "active_model": claude_latest_model or "Claude Opus 5.5",
        },
    }

    daily_list = [{"date": k, **v} for k, v in sorted(daily.items())]
    all_daily_list = [{"date": k, **v} for k, v in sorted(all_daily.items())]

    # Project breakdown
    projects = defaultdict(lambda: {"input": 0, "cached": 0, "output": 0, "thinking": 0, "total": 0, "sessions": 0, "turns": 0})
    for x in sliced_list:
        p = x["session"].get("project", "General")
        projects[p]["input"] += x["input"]
        projects[p]["cached"] += x["cached"]
        projects[p]["output"] += x["output"]
        projects[p]["thinking"] += x["thinking"]
        projects[p]["total"] += x["total"]
        projects[p]["sessions"] += 1
        projects[p]["turns"] += x["turns"]

    projects_list = sorted([{"name": k, **v} for k, v in projects.items()], key=lambda item: item["total"], reverse=True)

    total_prompt_requests = total_input + total_cached
    cache_hit_rate = (total_cached / total_prompt_requests * 100) if total_prompt_requests > 0 else 0

    recent_sessions_out = []
    for x in sliced_list:
        s = x["session"]
        last_ts = _session_last_ts(s)
        m_sorted = [
            m
            for m, vals in sorted(
                x["model_stats"].items(),
                key=lambda kv: kv[1][1] + kv[1][2] + kv[1][3],
                reverse=True,
            )
            if vals[0] > 0
        ]
        primary_m = m_sorted[0] if m_sorted else s.get("model", "Gemini 4")
        disp_m = primary_m if len(m_sorted) <= 1 else f"{primary_m} (+{len(m_sorted) - 1})"
        recent_sessions_out.append(
            {
                "convo_id": s["convo_id"],
                "title": s["title"],
                "project": s.get("project", "General"),
                "workspace_path": s.get("workspace_path", ""),
                "surface": s.get("surface", "IDE"),
                "is_active": 0 <= (now_ts - last_ts) < ACTIVE_WINDOW_SEC,
                "is_recent": 0 <= (now_ts - last_ts) < RECENT_WINDOW_SEC,
                "date": x["date"],
                "created_at": s["created_at"],
                " _sort_ts": last_ts,
                "duration_sec": x["duration_sec"],
                "turn_count": x["turns"],
                "total_tokens": x["total"],
                "input_tokens": x["input"],
                "cached_tokens": x["cached"],
                "output_tokens": x["output"],
                "thinking_tokens": x["thinking"],
                "tool_counts": x["tools"],
                "tool_errors": x["tool_errors"],
                "model": disp_m,
                "models_used": m_sorted,
            }
        )

    recent_sessions_out.sort(key=lambda r: (r["date"], r.pop(" _sort_ts", 0)), reverse=True)

    return {
        "time_range": {
            "start": start_date or (daily_list[0]["date"] if daily_list else ""),
            "end": end_date or (daily_list[-1]["date"] if daily_list else ""),
        },
        "summary": {
            "total_tokens": total_tokens,
            "total_input_tokens": total_input,
            "total_cached_tokens": total_cached,
            "total_output_tokens": total_output,
            "total_thinking_tokens": total_thinking,
            "total_sessions": len(sliced_list),
            "total_turns": total_turns,
            "cache_hit_rate_pct": round(cache_hit_rate, 1),
            "total_tool_calls": total_calls,
            "total_tool_errors": total_tool_errors,
            "tool_success_rate_pct": round(tool_success_rate, 1),
        },
        "costs": {
            "est_spend": round(est_spend, 2),
            "cost_without_cache": round(cost_without_cache, 2),
            "dollars_saved": round(dollars_saved, 2),
            "savings_pct": round(savings_pct, 1),
        },
        "streaks": {
            "active_days": len(dates_list) if (start_date or end_date) else len(all_dates_list),
            "current_streak": current_streak,
            "longest_streak": longest_streak,
        },
        "quota": quota_info,
        "hourly": hourly,
        "daily": daily_list,
        "all_daily": all_daily_list,
        "models": dict(models),
        "models_list": models_list,
        "surfaces": dict(surfaces),
        "projects": projects_list,
        "top_tools": sorted([{"name": k, "count": v} for k, v in all_tools.items()], key=lambda item: item["count"], reverse=True)[:15],
        "recent_sessions": recent_sessions_out[:100],
    }


def build_demo_sessions():
    """Deterministic sample ledger for UI testing and preview."""
    base = datetime.now().replace(hour=10, minute=30, second=0, microsecond=0)
    specs = [
        (0, "Demo Shop", "Gemini 4 Hydrogen", "IDE", 34, 41200, 812000, 18900, 5600, 95, {"run_command": 22, "read_file": 14, "edit_file": 9}),
        (0, "Demo API", "Claude Opus 5.5", "CLI", 12, 18500, 204000, 7600, 2300, 41, {"run_command": 9, "grep_search": 6}),
        (1, "Demo Shop", "Gemini 4 Carbon", "IDE", 47, 52300, 1150000, 24100, 7100, 132, {"run_command": 31, "read_file": 19, "write_file": 7}),
        (1, "Demo API", "Gemini 3.8 Flash", "IDE", 8, 9400, 88000, 3200, 900, 22, {"read_file": 5, "run_command": 4}),
        (2, "Demo Shop", "Claude Sonnet 5.5", "CLI", 21, 27600, 402000, 11800, 3400, 64, {"run_command": 15, "grep_search": 8}),
    ]
    sessions = {}
    for i, (ago, project, model, surface, turns, inp, cached, out, think, dur_min, tools) in enumerate(specs):
        start = base - timedelta(days=ago)
        end = start + timedelta(minutes=dur_min)
        mtime = int(end.timestamp())
        sessions[f"demo-session-{i:02d}"] = {
            "convo_id": f"demo-session-{i:02d}",
            "mtime": mtime,
            "surface": surface,
            "created_at": start.strftime("%Y-%m-%d %H:%M:%S"),
            "date": start.strftime("%Y-%m-%d"),
            "duration_sec": dur_min * 60,
            "model": model,
            "project": project,
            "workspace_path": "",
            "title": f"Demo: {project} task #{i + 1}",
            "turn_count": turns,
            "input_tokens": inp,
            "cached_tokens": cached,
            "output_tokens": out,
            "thinking_tokens": think,
            "total_tokens": inp + cached + out,
            "tool_counts": tools,
            "tool_errors": 1 if i % 4 == 0 else 0,
        }
    return sessions


if __name__ == "__main__":
    force_sync = "--force" in sys.argv or "--rebuild" in sys.argv
    if "--demo" in sys.argv:
        sessions = build_demo_sessions()
    else:
        sessions = sync_all_sessions(force=force_sync)

    if "--json" in sys.argv:
        start_date = None
        end_date = None
        for i, arg in enumerate(sys.argv):
            if arg == "--start" and i + 1 < len(sys.argv):
                start_date = sys.argv[i + 1]
            if arg == "--end" and i + 1 < len(sys.argv):
                end_date = sys.argv[i + 1]
        data = generate_analytics(sessions, start_date, end_date)
        print(json.dumps(data))
    else:
        data = generate_analytics(sessions)
        s = data["summary"]
        c = data["costs"]
        st = data["streaks"]
        print("==================================================")
        print("      ANTIGRAVITY USAGE INTELLIGENCE REPORT      ")
        print("==================================================")
        print(f"Total Sessions:         {s['total_sessions']}")
        print(f"Total Agent Turns:      {s['total_turns']:,}")
        print(f"Non-Cached Input:       {s['total_input_tokens']:,}")
        print(f"Cached Input (Read):    {s['total_cached_tokens']:,}")
        print(f"Output Tokens:          {s['total_output_tokens']:,} (incl. Thinking: {s['total_thinking_tokens']:,})")
        print(f"Total Processed Tokens: {s['total_tokens']:,}")
        print(f"Cache Savings Ratio:    {s['cache_hit_rate_pct']}%")
        print(f"Estimated Spend:        ${c['est_spend']:.2f} (Without Cache: ${c['cost_without_cache']:.2f})")
        print(f"Dollars Saved by Cache: ${c['dollars_saved']:.2f} ({c['savings_pct']}% saved)")
        print(f"Coding Streak:          {st['current_streak']} days active (Best: {st['longest_streak']} days)")
        print(f"Tool Reliability:       {s['tool_success_rate_pct']}% ({s['total_tool_calls']:,} calls / {s['total_tool_errors']} retries)")
        print("==================================================")
