#!/usr/bin/env python3
"""RAGFlow Graph operator incremental configuration; run from the project root with uv."""
import argparse, copy, datetime, getpass, json, os, pathlib, sys, urllib.request, urllib.error
from http.client import HTTPException
from eco_agri.settings import environment, operator_settings

ENV = environment(pathlib.Path(__file__).resolve().parent)
BASE = ENV.get('RAGFLOW_URL')
GROUP = ENV.get('RAGFLOW_OPERATOR_GROUP_ID')
OPERATOR = operator_settings(pathlib.Path(__file__).resolve().parent)

def merge(old, new, replace=False):
    """按类型键合并已校验的模板字段，返回独立副本。

    默认补充缺失或空白字段，保留已有人工规则。显式替换时才覆盖非空字段。
    """
    if not isinstance(old,list): raise ValueError('fields 必须为数组')
    result=copy.deepcopy(old); index={}
    for item in result:
        key=item['type'].strip().casefold()
        if not key or key in index: raise ValueError('已有空白或重复类型：'+key)
        index[key]=item
    for item in new:
        key=item['type'].casefold()
        if key not in index:
            result.append(copy.deepcopy(item)); print('新增',item['type'])
        else:
            current=index[key]
            for k,v in item.items():
                if replace or not str(current.get(k) or '').strip(): current[k]=v
    return result

def config_update(c,args):
    """将项目规则合并到已选图谱模板。

    RAGFlow v1.0.0 编译器使用规范字段名，界面可能使用别名。已有两种表示且内容冲突时
    停止，交由维护者确认哪套规则有效。
    """
    c=copy.deepcopy(c)
    for canonical,alias,raw in [('entity','EntitySpecification',OPERATOR.entities),('relation','RelationSpecification',OPERATOR.relations)]:
        sections=[c[k] for k in (canonical,alias) if k in c]
        if not sections: raise ValueError(f'未识别 {canonical}/{alias} 配置；停止写入')
        if any(not isinstance(s,dict) or not isinstance(s.get('fields'),list) for s in sections): raise ValueError('配置结构不符，停止写入')
        if len(sections)==2 and sections[0]!=sections[1]: raise ValueError(f'{canonical} 与 {alias} 内容不一致，需人工检查')
        section=copy.deepcopy(sections[0]); section['fields']=merge(section['fields'],[field.model_dump() for field in raw],args.replace)
        # 两种表示共用同一份合并结果，保持界面与编译器读取的规则一致。
        c[canonical]=copy.deepcopy(section)
        if alias in c: c[alias]=copy.deepcopy(section)
        print(canonical, '最终总数',len(section['fields']))
    if args.replace or not str(c.get('global_rules') or '').strip(): c['global_rules']=OPERATOR.global_rules
    # 重分片字段随版本变化，只修改远端已有的已知文本字段。
    for key in ('rechunking_rules','rechunk_rules'):
        if key in c and isinstance(c[key],str) and (args.replace or not c[key].strip()): c[key]=OPERATOR.rechunk_rules
    return c

class NoRedirect(urllib.request.HTTPRedirectHandler):
    """将完整浏览器授权头限定在操作者指定的端点，拒绝自动跳转。"""
    def redirect_request(self,*a,**kw): return None

def main():
    """先导出指定算子组，再生成预览或恢复提案。仅 `--apply` 可写入远端，并在写后回读。"""
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base-url',default=BASE); p.add_argument('--group-id',default=GROUP)
    p.add_argument('--api-prefix',default='/api/v1'); p.add_argument('--apply',action='store_true'); p.add_argument('--replace',action='store_true',help='覆盖同名类型及已识别全局规则')
    p.add_argument('--restore',type=pathlib.Path); p.add_argument('--export-only',action='store_true'); p.add_argument('--template-id')
    a=p.parse_args()
    if not a.base_url or not a.group_id: p.error('请在 .env 配置 RAGFLOW_URL 与 RAGFLOW_OPERATOR_GROUP_ID')
    token = ENV.get('RAGFLOW_AUTHORIZATION') or getpass.getpass('浏览器 Authorization 请求头完整值（不回显）: ')
    if not token or token.startswith(' ') or any(not 32 <= ord(character) <= 126 for character in token):
        p.error('RAGFLOW_AUTHORIZATION 格式无效')
    url=a.base_url.rstrip('/')+'/'+a.api_prefix.strip('/')+'/compilation-template-groups/'+a.group_id
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def request(method,payload=None):
        """调用指定组的接口，只将可安全显示的状态码或异常类型交给 CLI。"""
        try:
            req=urllib.request.Request(url, data=None if payload is None else json.dumps(payload,ensure_ascii=False).encode(),headers={'Authorization':token,'Content-Type':'application/json','Accept':'application/json'},method=method)
            with opener.open(req,timeout=OPERATOR.timeout_seconds) as res:
                obj=json.load(res)
        except urllib.error.HTTPError as exc:
            raise ValueError(f'RAGFlow 请求失败（HTTP {exc.code}）') from None
        except (HTTPException, OSError, ValueError) as exc:
            raise ValueError(f'RAGFlow 请求失败（{type(exc).__name__}）') from None
        if not isinstance(obj, dict) or obj.get('code') != 0:
            code = obj.get('code') if isinstance(obj, dict) else None
            raise ValueError(f'API 业务错误 {code}' if type(code) is int else 'API 返回无效业务响应')
        return obj.get('data')
    def check(g):
        if not isinstance(g,dict) or g.get('id')!=a.group_id or not isinstance(g.get('templates'),list): raise ValueError('返回的组ID或结构不匹配')
        if any(not isinstance(t,dict) or not t.get('id') or not isinstance(t.get('config'),dict) for t in g['templates']): raise ValueError('子模板结构不匹配')
        return g
    def payload(g):
        """筛出写接口使用的字段，也用同一投影比较备份、提案和回读结果。"""
        return {'name':g['name'],'description':g.get('description',''),'templates':[{k:t[k] for k in ('id','name','description','kind','config') if k in t} for t in g['templates']]}
    export_dir = ENV.get('ECOAGRI_OPERATOR_EXPORT')
    if not export_dir: p.error('请在 .env 配置 ECOAGRI_OPERATOR_EXPORT')
    directory = pathlib.Path(export_dir)
    directory.mkdir(parents=True, exist_ok=True)
    def save(path,obj):
        fd=os.open(directory / path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w',encoding='utf8') as f: json.dump(obj,f,ensure_ascii=False,indent=2)
    before=check(request('GET')); stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'); backup=f'ecoagri-backup-{stamp}.json'; save(backup,before)
    print('备份:',backup,'组:',before['name'])
    if a.export_only:return
    desired=copy.deepcopy(before)
    if a.restore:
        desired=check(json.loads(a.restore.read_text(encoding='utf8')))
        if {t['id'] for t in desired['templates']}!={t['id'] for t in before['templates']}: raise ValueError('恢复文件子模板ID不同，拒绝恢复')
    else:
        graphs=[t for t in desired['templates'] if t.get('kind') in ('graph','knowledge_graph') or t['config'].get('kind') in ('graph','knowledge_graph')]
        if a.template_id: graphs=[t for t in graphs if t['id']==a.template_id]
        if len(graphs)!=1: raise ValueError('必须定位唯一Graph模板；请检查备份并指定 --template-id')
        graphs[0]['config']=config_update(graphs[0]['config'],a)
    proposed=f'ecoagri-proposed-{stamp}.json'; save(proposed,payload(desired)); print('拟提交配置:',proposed)
    if payload(before)==payload(desired): print('无变更'); return
    if not a.apply: print('预览完成，未写入。确认后加 --apply。');return
    # 写入前重新读取，发现备份后已有他人修改时保留现场并要求重新预览。
    if payload(check(request('GET')))!=payload(before): raise ValueError('配置在读取后发生变化，请重新预览')
    request('PUT',payload(desired))
    after=check(request('GET')); save(f'ecoagri-after-{stamp}.json',after)
    if payload(after)!=payload(desired): raise ValueError('保存后内容与预期不完全一致；请检查after和备份，勿盲目重试')
    print('保存成功，重新读取校验一致。')
if __name__=='__main__':
    try: main()
    except Exception as e: print('停止:',e,file=sys.stderr); sys.exit(1)
