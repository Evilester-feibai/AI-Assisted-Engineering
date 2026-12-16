"""Turn provider output into an editable first brief, keeping its original text."""
import json
import re
import time
from urllib.parse import urlsplit

from model_api import completion, deadline, UnsupportedJsonMode

PROMPTS = {'goal':'研究问题','evidence':'材料与依据','method':'核查与反证','delivery':'输出与交接'}
ITEMS = {'goal':'参考研究目标','progress':'当前进度','history':'决策与历史尝试','unresolved':'未解决问题'}
OUTPUT_TOKENS = 8192


def partial_object(text, start=0, depth=0):
    """Read complete JSON values from an unfinished object without inventing text."""
    result = {}
    decoder = json.JSONDecoder()
    pos = start + 1
    if depth > 4:
        return result, pos, False
    while pos < len(text):
        pos = len(text) - len(text[pos:].lstrip())
        if pos >= len(text):
            break
        if text[pos] == '}':
            return result, pos + 1, True
        try:
            key, end = decoder.raw_decode(text, pos)
            if not isinstance(key, str):
                break
            pos = len(text) - len(text[end:].lstrip())
            if pos >= len(text) or text[pos] != ':':
                break
            pos = len(text) - len(text[pos + 1:].lstrip())
            if pos >= len(text):
                break
            if text[pos] == '{':
                value, pos, complete = partial_object(text, pos, depth + 1)
                result[key] = value
                if not complete:
                    break
            else:
                value, pos = decoder.raw_decode(text, pos)
                result[key] = value
            pos = len(text) - len(text[pos:].lstrip())
            if pos < len(text) and text[pos] == ',':
                pos += 1
            elif pos >= len(text) or text[pos] != '}':
                break
        except ValueError:
            break
    return result, pos, False


def object_in_reply(text):
    try:
        obj = json.loads(text)
    except ValueError:
        # A single fenced object may have a short introduction or closing sentence.
        blocks = re.findall(r'```(?:json)?\s*(.*?)```', text, re.I | re.S)
        candidate = blocks[0] if len(blocks) == 1 else text[text.find('{'):text.rfind('}') + 1]
        try:
            obj = json.loads(candidate)
        except ValueError:
            start = text.find('{')
            return partial_object(text, start)[0] if start >= 0 else {}
    return obj if isinstance(obj, dict) else {}


def missing_fields(obj):
    missing = []
    for group, keys in [('sections', PROMPTS), ('research_brief', ITEMS)]:
        values = obj.get(group)
        values = values if isinstance(values, dict) else {}
        for key in keys:
            value = values.get(key)
            if group == 'research_brief' and isinstance(value, dict):
                value = value.get('text')
            if not isinstance(value, str) or not value.strip():
                missing.append((group, key))
    return missing


def answer_text(message):
    content = message.get('content')
    if isinstance(content, list):
        content = ''.join(part['text'] for part in content if isinstance(part, dict)
                          and part.get('type') in ('text','output_text') and isinstance(part.get('text'), str))
    return content if isinstance(content, str) else ''


async def receive_brief(keys, instruction, payload):
    if keys['A'].get('mock'):
        from demo_agent import reply
        return json.dumps(reply('A', payload), ensure_ascii=False), 'stop', None
    messages = [{'role':'system', 'content':instruction},
                {'role':'user', 'content':json.dumps(payload, ensure_ascii=False)}]
    # Drafting has no tool calls. Official DeepSeek supports a non-thinking mode.
    disable_thinking = urlsplit(keys['A']['base']).hostname == 'api.deepseek.com'
    json_mode = True

    async def request():
        nonlocal json_mode
        try:
            return await completion('A', keys, messages, 'first_analysis', json_mode=json_mode,
                                    max_tokens=OUTPUT_TOKENS, timeout=600, disable_thinking=disable_thinking)
        except UnsupportedJsonMode:
            json_mode = False
            return await completion('A', keys, messages, 'first_analysis', max_tokens=OUTPUT_TOKENS,
                                    timeout=600, disable_thinking=disable_thinking)

    limit = min(deadline.get() or float('inf'), time.monotonic() + 600)
    token = deadline.set(limit)
    try:
        message = await request()
        raw = answer_text(message)
        finish = message.get('_finish_reason')
        parsed = object_in_reply(raw)
        missing = missing_fields(parsed)
        recovery = {'parsed':parsed, 'summary':'', 'notes':[]}
        if missing and finish != 'content_filter':
            if raw.strip():
                messages.append({'role':'assistant', 'content':raw})
            messages.append({'role':'user', 'content':
                '上次回复未收齐全部栏目。请只补写以下缺少的字段，返回 JSON 对象，仍使用 sections 与 research_brief 两组键：'
                + json.dumps(missing, ensure_ascii=False)
                + '。每段最多 220 字，无依据时简述缺件，总回复不超过 3000 字。不要重复已完整返回的字段。'
                '仅使用原材料提供的编号作引用；证据缺少时填空引用并说明缺口。请直接输出完整短句和闭合的 JSON。'})
            try:
                following = await request()
                extra_raw = answer_text(following)
                extra = object_in_reply(extra_raw)
                for group, key in missing:
                    values = extra.get(group)
                    if isinstance(values, dict) and key in values:
                        if not isinstance(parsed.get(group), dict):
                            parsed[group] = {}
                        parsed[group][key] = values[key]
                raw = '【首次回复】\n' + raw + '\n\n【自动补收回复】\n' + extra_raw
                finish = following.get('_finish_reason')
                recovery['summary'] = '已自动补收一次，请核对简报与材料来源。'
            except ValueError as exc:
                recovery['notes'].append('自动补收未完成。'+str(exc)+'。已保留首次收到的内容。')
        return raw, finish, recovery
    finally:
        deadline.reset(token)


def editable_brief(raw, finish, materials, previous, recovery=None):
    obj = recovery['parsed'] if recovery else object_in_reply(raw)
    notes = list(recovery['notes']) if recovery else []
    missing_labels = []
    retained_prompts = []
    if finish == 'length':
        notes.append('服务报告输出已达长度上限。已提取完整返回的字段，请核对句意并补齐空栏。')
    elif finish == 'content_filter':
        notes.append('服务报告内容过滤中止了生成。请核对收到的部分。')
    if not raw.strip():
        notes.append('服务没有返回可显示的答案正文。可重新生成或手工填写。')
    elif not obj:
        notes.append('正文未能解析为简报对象。可展开原始回复，复制需要的内容。')

    def group(key):
        val = obj.get(key)
        return val if isinstance(val, dict) else {}

    def field(value, label):
        if not isinstance(value, str) or not value.strip():
            missing_labels.append(label)
            return ''
        if len(value.strip()) > 1200:
            notes.append(label + '超过 1200 字，请在确认前精简。')
        return value.strip()

    refs = {m['ref'] for m in materials}
    sections = {}
    for key, name in PROMPTS.items():
        val = field(group('sections').get(key), '提示词「'+name+'」')
        if not val and previous and key in previous:
            val = previous[key]
            missing_labels.pop()
            retained_prompts.append(name)
        sections[key] = val
    brief = {}
    for key, name in ITEMS.items():
        item = group('research_brief').get(key)
        item = item if isinstance(item, dict) else {'text':item}
        ref = item.get('ref')
        if ref is not None and ref != '' and (not isinstance(ref, str) or ref not in refs):
            notes.append('「'+name+'」的引用无法匹配材料，请重新选择来源或标为待补。')
        brief[key] = {'text':field(item.get('text'), '简报「'+name+'」'),
                      'ref':ref if isinstance(ref, str) and ref in refs else ''}
    if missing_labels:
        notes.append('请补全'+'、'.join(missing_labels)+'。')
    if retained_prompts:
        notes.append('已保留本次提交的提示词，包括'+'、'.join(retained_prompts)+'。')
    total = sum(len(value) for value in sections.values()) + sum(len(item['text']) for item in brief.values())
    if total > 3000:
        notes.append('正文超过约定的三千字，请在审阅时精简。原始回复已完整保留。')
    return {'sections':sections, 'research_brief':brief, 'raw_reply':raw, 'receipt_notes':notes,
            'receipt_summary':recovery['summary'] if recovery else ''}
