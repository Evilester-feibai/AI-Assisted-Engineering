export function normalizeBase(value){
  const url=new URL(value.trim());
  if(url.username||url.password||url.search||url.hash)throw Error('接口地址不能包含账号、密码、查询参数或片段');
  if(url.protocol!=='https:'&&!(url.protocol==='http:'&&['localhost','127.0.0.1','[::1]'].includes(url.hostname)))throw Error('API 需使用 HTTPS，本地 localhost 可使用 HTTP');
  const base=url.href.replace(/\/+$/,'');
  return base.endsWith('/chat/completions')?base:base+'/chat/completions';
}

export function credentialForEndpoint(key,boundOrigin,base){
  const origin=new URL(normalizeBase(base)).origin;
  if(!key||origin!==boundOrigin)throw Error('API 域名已变化或密钥未设置。请清除旧密钥，再填写该服务的密钥。');
  return key;
}
