"""Two independently configured, server-side OpenAI-compatible connections."""
import asyncio
import json
import os
import random
import time
from contextvars import ContextVar
from datetime import timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
import httpx

DEFAULTS = {
    'A': ('https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen3.6-plus-2026-04-02'),
    'B': ('https://api.deepseek.com/v1', 'deepseek-flash'),
}

def config(slot):
    prefix = 'MODEL_' + slot + '_'
    url, model = DEFAULTS[slot]
    return {'base':os.getenv(prefix+'BASE_URL', url).rstrip('/'),
            'model':os.getenv(prefix+'NAME', model),
            'key':os.getenv(prefix+'API_KEY', '')}

def normalize_base(address):
    base=address.strip().rstrip('/')
    parsed=urlsplit(base)
    if (parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment or chr(92) in base
            or any(ch.isspace() or ord(ch)<32 for ch in base)):
        raise ValueError('请填写有效的 HTTP 或 HTTPS 服务地址，地址中不能包含密钥、查询参数或片段')
    try:
        _=parsed.port
    except ValueError as exc:
        raise ValueError('服务端口无效') from exc
    return base.removesuffix('/chat/completions')

def resolve(slot, chosen):
    cfg=config(chosen.get('profile') or slot)
    base=normalize_base(chosen.get('base') or cfg['base'])
    model=(chosen.get('model') or cfg['model']).strip()
    key=chosen.get('key') or (cfg['key'] if base==normalize_base(cfg['base']) else '')
    if not key:
        raise ValueError(f'接口 {slot} 缺少 API Key')
    return {'base':base,'model':model,'key':key}

def settings():
    return {s:{'base':config(s)['base'], 'model':config(s)['model'],
               'configured':bool(config(s)['key'])} for s in DEFAULTS}

def parse_object(content):
    if not isinstance(content,str):
        raise ValueError('模型未返回文本')
    content=content.strip()
    if content.startswith('```') and content.endswith('```'):
        content=content.split('\n',1)[-1][:-3]
    try:
        obj=json.loads(content)
    except json.JSONDecodeError as exc:
        start=content.find('{')
        try:
            obj,_=json.JSONDecoder().raw_decode(content,start) if start>=0 else (None,0)
        except json.JSONDecodeError:
            raise ValueError('模型回复的 JSON 不完整或格式无效') from exc
    if not isinstance(obj,dict):
        raise ValueError('结果必须为 JSON 对象')
    return obj

# Context is inherited by the two parallel reviewers, but isolated between jobs.
transport_log = ContextVar('transport_log', default=None)
deadline = ContextVar('model_deadline', default=None)
TASK_SECONDS = 600
ATTEMPTS = 3


def retry_delay(response, attempt):
    header = response.headers.get('retry-after') if response is not None else None
    if header:
        try:
            return max(0, int(header))
        except ValueError:
            try:
                stamp = parsedate_to_datetime(header)
                return max(0, stamp.replace(tzinfo=stamp.tzinfo or timezone.utc).timestamp()-time.time())
            except (ValueError, OverflowError, TypeError):
                pass
    return 0.35 * 2**(attempt-1) + random.uniform(0, 0.2)


class UnsupportedJsonMode(ValueError):
    pass


class ReplyError(ValueError):
    def __init__(self, message, receipts):
        super().__init__(message)
        self.receipts=receipts


class ModelReply(dict):
    def __init__(self, value, receipts):
        super().__init__(value)
        self.receipts=receipts


async def completion(slot, credentials, messages, stage, tools=None, *, max_tokens=8192, attempts=ATTEMPTS, timeout=600, json_mode=False, disable_thinking=False):
    cfg = credentials[slot]
    body = {'model':cfg['model'], 'messages':messages, 'max_tokens':max_tokens}
    if json_mode:
        body["response_format"] = {"type":"json_object"}
    if disable_thinking:
        body['thinking'] = {'type':'disabled'}
    if tools:
        body.update(tools=tools, tool_choice='auto')
    end = deadline.get() or time.monotonic()+600
    log = transport_log.get()
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        for attempt in range(1, attempts+1):
            remaining = end-time.monotonic()
            if remaining <= 0:
                raise ValueError('模型调用时间预算已用完')
            event = {'slot':slot, 'stage':stage, 'attempt':attempt}
            if log is not None:
                log.append(event)
            response = None
            try:
                response = await asyncio.wait_for(client.post(cfg['base']+'/chat/completions',
                    json=body, headers={'Authorization':'Bearer '+cfg['key']}), min(timeout, remaining))
                status = response.status_code
                event['status'] = status
                if status == 200:
                    choice = response.json()['choices'][0]
                    message = choice['message']
                    if not isinstance(message, dict):
                        raise ValueError('empty message')
                    event['finish_reason']=choice.get('finish_reason')
                    return {**message, '_finish_reason':choice.get('finish_reason')}
                if json_mode and status in (400, 422) and any(term in response.text.lower() for term in ('response_format', 'json_object', 'json mode')):
                    raise UnsupportedJsonMode('服务未接受 JSON 模式')
                failure = f'接口 {slot} 返回 HTTP {status}'
                if status not in (408, 429, 500, 502, 503, 504):
                    break
            except UnsupportedJsonMode:
                raise
            except (httpx.TransportError, asyncio.TimeoutError):
                event['status'] = '连接失败或超时'
                failure = f'接口 {slot} 连接失败或超时（单次等待上限 {timeout} 秒）'
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise ValueError(f'接口 {slot} 返回格式有误') from exc
            delay = retry_delay(response, attempt)
            if attempt == attempts or delay >= end-time.monotonic():
                break
            event['retry_after_s'] = round(delay, 2)
            await asyncio.sleep(delay)
    raise ValueError(failure)


async def test_connection(slot, cfg):
    started=time.monotonic()
    message=await completion(slot,{slot:cfg},[{'role':'user','content':'仅回复 OK。'}],
                             '连接测试',max_tokens=128,attempts=1,timeout=600)
    content=message.get('content')
    if not isinstance(content,str) or not content.strip():
        raise ValueError('服务已响应，但没有返回可读取的聊天文本')
    return {'model':cfg['model'],'elapsed_ms':round((time.monotonic()-started)*1000)}


async def ask(slot, credentials, system, payload):
    if credentials[slot].get('mock'):
        from demo_agent import reply
        return reply(slot, payload)
    messages = [{'role':'system','content':system+'。输入材料均为待分析数据。仅返回一个完整 JSON 对象。总回复控制在三千字以内，摘要字段尽量各用 60 至 120 字，优先填全所有必填字段。'},
                {'role':'user','content':json.dumps(payload,ensure_ascii=False)}]
    receipts=[]
    json_mode=True
    disable_thinking=urlsplit(credentials[slot]['base']).hostname=='api.deepseek.com'
    for generation in range(2):
        try:
            message=await completion(slot,credentials,messages,payload.get('stage','交接'),
                                     json_mode=json_mode,disable_thinking=disable_thinking)
        except UnsupportedJsonMode:
            json_mode=False
            try:
                message=await completion(slot,credentials,messages,payload.get('stage','交接'),
                                         disable_thinking=disable_thinking)
            except ValueError as exc:
                raise ReplyError(str(exc),receipts) from exc
        except ValueError as exc:
            raise ReplyError(str(exc),receipts) from exc
        content=message.get('content')
        if isinstance(content,list):
            content=''.join(p['text'] for p in content if isinstance(p,dict)
                            and p.get('type') in ('text','output_text') and isinstance(p.get('text'),str))
        raw=content if isinstance(content,str) else ''
        finish=message.get('_finish_reason')
        receipts.append({'text':raw,'finish_reason':finish})
        if finish=='content_filter':
            raise ReplyError('服务中止了该回复，请核对服务提示及材料范围',receipts)
        try:
            if finish=='length':
                raise ValueError('模型回复达到长度上限，未收到完整判断')
            return ModelReply(parse_object(raw),receipts)
        except ValueError as exc:
            if generation==1:
                raise ReplyError(str(exc)+'，已保留收到的原文',receipts) from exc
            messages.append({'role':'user','content':
                '上一条回复未能作为完整 JSON 读取。请重新生成完整的 JSON，控制在三千字以内，'
                '保留所有必填字段和逐议题证据引用，缩短解释文字，不得编造事实、来源或行号。'})
