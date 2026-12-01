#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""村里人答话：TA在游戏里对村民说话 → talk_queue.json（push触发本workflow）
   判定者（GLM）按该村民的人设和村况回话 → replies.json → 前端轮询显示。
   「村里人想好了才答话」——异步，延迟1-2分钟。
   并发说明：TA连说两句可能两个run并发——答重了前端按id去重，不做锁。"""
import json, urllib.request, urllib.error, time, os, sys
# v109：生计/心愿状态进答话（问「你想要啥」答得出来）
try:
    ECO_M = json.load(open('villagers_memory.json'))
    ECO_STORE = ECO_M.get('store') or {}
    ECO_WISH = ECO_M.get('wishes') or {}
    ECO_HUNGRY = ECO_M.get('hungry') or []
except Exception:
    ECO_STORE, ECO_WISH, ECO_HUNGRY = {}, {}, []

V = json.load(open('villagers.json'))
Q = json.load(open('talk_queue.json'))
C = json.load(open('chronicle.json'))
try:
    R = json.load(open('replies.json'))
    if 'replies' not in R: R = {'replies': []}
except Exception:
    R = {'replies': []}
try:
    M = json.load(open('villagers_memory.json'))
    if 'mem' not in M: M['mem'] = {}
    if 'minds' not in M: M['minds'] = {}
except Exception:
    M = {'moodDay': 0, 'minds': {}, 'mem': {}, 'today': {}}

if not Q:
    print('queue空，退出')
    sys.exit(0)

# 九户人设：婚育命定+性格底稿（1990年代豫北，话短实在，不书面）
PERS = {
 '满仓': '四十来岁，最早张罗安家的，实诚话短，天天看日头算婚期（第4天娶凤兰），操心盖房',
 '建军': '二十七八，光棍，独门独院，话冲心软，谁家有活都搭手',
 '秀兰': '三十来岁，利落眼睛毒，看材料一眼估出数（第7天嫁秋生）',
 '凤兰': '三十来岁，热肠爱张罗，锅里总给人留着（第4天嫁满仓）',
 '秋生': '三十来岁，手巧木工，话不多，干活的时候哼梆子（第7天娶秀兰）',
 '爱香': '三十来岁，爽利嗓门亮（第7天嫁来福）',
 '长贵': '四十来岁，营地的老大哥，稳当话慢（第16天娶银锁）',
 '来福': '三十来岁，勤快，天不亮就起（第7天娶爱香）',
 '银锁': '三十来岁，精细，账算得清（第16天嫁长贵）',
}

day = int((time.time() * 1000 - V['up']) / 86400000)
recent = C.get('chapters', [])[-2:]
recent_txt = ' '.join((ch.get('text') or '')[:150] for ch in recent)

replied = []
failed = []
for item in Q:
    npc = (item.get('npc') or '').strip()
    who = (item.get('name') or '客').strip()[:20]
    text = (item.get('text') or '').strip()[:300]
    if not npc or not text:
        continue
    pers = PERS.get(npc, '村里人，实在')
    # 该村民的记忆（最近5轮，跨天持久——v81意识层）
    mem = M.get('mem', {}).get(npc) or []
    st = ECO_STORE.get(npc) or {}
    st_txt = '、'.join('%s%s' % (k, v) for k, v in sorted(st.items(), key=lambda x: -x[1]) if v > 0) or '家底薄'
    w = ECO_WISH.get(npc)
    w_txt = ('心里正惦记：%s' % w.get('note', '')) if w else '眼下没什么特别想要的'
    fav = (ECO_M.get('favor') or {}).get(npc, 0)
    fav_txt = ''
    if fav >= 2:
        my_gifts = [t for t in (ECO_M.get('trades') or []) if t.get('kind') == 'gift' and t.get('b') == npc][-2:]
        my_backs = [t for t in (ECO_M.get('trades') or []) if t.get('kind') == 'give-back' and t.get('a') == npc][-1:]
        g_txt = '；'.join('%s送过你家%s' % (t.get('a'), t.get('give')) for t in my_gifts)
        b_txt = ('你回过%s' % my_backs[0].get('give')) if my_backs else ''
        fav_txt = '\n这位同志跟你家有交情（帮过忙、送过东西：%s%s）。答话带着这份熟络——道谢、念旧情，或者把回礼的话递出去（「这你拿着」）。' % (g_txt, ('，' + b_txt) if b_txt else '')
    eco_txt = '\n他家里的家底：%s。%s。%s%s' % (st_txt, w_txt, ('家里正断顿，愁吃的，话里要有这个难处。' if npc in ECO_HUNGRY else ''), fav_txt)
    # v153：判定者开口——他不是九户的人，是管村库、排建设、记账的（12/1审计：NPC实体补齐，答话也认他；
    # TA 11/19「你一直回复我有，但我从来没有感觉到他的存在过」——能问能答才算在）
    if npc == '判定者':
        _ck = M.get('cunKu') or {}
        _sat = M.get('satisfy') or {}
        _fb = (M.get('build_feedback') or [])[:3]
        pers = '判定者，村里管事的，守在议事堂门口，不是九户的人。话短，说的都是账上的事，不客套不空许愿'
        eco_txt = '\n你管的账：村库钱%s粮%s木%s石%s种子%s份；村人心气%s分（%s）；最近的工：%s。同志问村里的事照实答——成了说成了，没成说不成和为什么，缺料说缺多少。' % (
            _ck.get('钱', '?'), _ck.get('粮', '?'), _ck.get('木', '?'), _ck.get('石', '?'), _ck.get('种子', '?'),
            _sat.get('score', '?'), '、'.join(_sat.get('lines') or []) or '还没算过',
            '；'.join(('成：' if f.get('ok') else '没成：') + (f.get('note') or '') for f in _fb) or '还没派过新工')
    hist_txt = '\n'.join('（%s对你说「%s」，你答了「%s」——你记得这事）' % (x.get('name'), (x.get('text') or '')[:50], (x.get('reply') or '')[:50]) for x in mem[-5:]) or '（还没跟TA说过话）'
    # 今天的心事
    mind = M.get('minds', {}).get(npc)
    mind_txt = ('你今天心里正惦记着：%s——答话时可以从这里头带出来。\n' % mind.get('thought','')) if mind else ''
    # v129：TA捎话时带来的世界快照（前端sendTalk附ctx）——对话层和气泡层接上：GLM知道眼下节令、天气、农时、粮情、自己刚才念叨过什么
    ctx = item.get('ctx') or {}
    ctx_lines = []
    wmap = {'snow': '外头正下着雪', 'rain': '外头正下雨', 'clear': '今儿天晴'}
    if ctx.get('weather'):
        ctx_lines.append(wmap.get(ctx['weather'], ''))
    if ctx.get('seas'):
        ctx_lines.append('节气上是%s（%s）' % (ctx.get('seas'), ctx.get('jie', '')))
    fmap = {'wheat_g': '麦子正长', 'wheat_r': '麦子熟了正收', 'stubble': '地刚收完', 'corn_g': '玉米正长', 'corn_r': '玉米熟了正收'}
    if ctx.get('farm'):
        ctx_lines.append(fmap.get(ctx['farm'], ''))
    if isinstance(ctx.get('grain'), int):
        ctx_lines.append('村库粮只剩%d——粮荒压着全村' % ctx['grain'] if ctx['grain'] < 40 else '村库粮还有%d' % ctx['grain'])
    if ctx.get('bubble'):
        ctx_lines.append('他刚走近时你正念叨「%s」——接着这话茬往下说也行' % str(ctx['bubble'])[:40])
    ctx_txt = ('\n眼前的光景：%s。话里带着这份时节感。\n' % '；'.join(x for x in ctx_lines if x)) if ctx_lines else ''
    role = ('你是河滩村的判定者——村里管事的，守在议事堂门口。%s。' % pers) if npc == '判定者' else ('你是河滩村的村民「%s」。%s。' % (npc, pers))   # v153
    prompt = """%s
村子现状（安家第%d天）：九户在河滩和营地两边盖房，婚事都定了：满仓配凤兰第4天、秋生配秀兰第7天、来福配爱香第7天、长贵配银锁第16天，建军单身。最近村里的事：%s
%s
%s
%s
%s
现在%s（村里能看见的一个人，大家当稀客处，不当外人）对你说：「%s」
你回一段话——豫北庄稼人口吻，实在，30到80字，不书面，不解释自己是村民，不提AI不提游戏。可以问回去一句。
只输出回话本身，不要引号不要前缀。""" % (role, day, recent_txt[:250], ctx_txt, mind_txt, eco_txt, hist_txt, who, text)

    def call(model):
        # max_tokens 1024：4.7-flash带思考链，200全花在思考上（finish=length content空——10/25端到端实测）
        body = json.dumps({'model': model, 'messages': [{'role': 'user', 'content': prompt}], 'max_tokens': 1024, 'temperature': 0.9}).encode()
        req = urllib.request.Request('https://open.bigmodel.cn/api/paas/v4/chat/completions', data=body,
            headers={'Authorization': 'Bearer ' + os.environ['ZHIPU_KEY'], 'Content-Type': 'application/json'})
        r = json.load(urllib.request.urlopen(req, timeout=90))
        ch = r['choices'][0]
        c = ((ch.get('message') or {}).get('content') or '').strip()
        if not c:
            raise RuntimeError('empty finish=%s' % ch.get('finish_reason'))
        return c

    try:
        try:
            reply = call('glm-4.7-flash')
        except urllib.error.HTTPError as e:
            if e.code == 429:
                print('4.7-flash限流，降4-flash')
                reply = call('glm-4-flash')
            else:
                raise
        except RuntimeError as e:
            print('4.7-flash空答(%s)，降4-flash' % str(e)[:50])
            reply = call('glm-4-flash')
    except Exception as e:
        print('答话失败(%s)：%s——留在queue' % (npc, str(e)[:60]))
        failed.append(item.get('id'))
        continue   # 失败的留在queue，下个run再答
    replied.append({'id': item.get('id'), 'npc': npc, 'name': who, 'text': text, 'reply': reply[:200], 'rt': int(time.time() * 1000)})
    # 记进该户的记忆（跨天持久，cap 30——v81）
    try:
        memall = M.setdefault('mem', {}).setdefault(npc, [])
        memall.append({'t': int(time.time() * 1000), 'name': who, 'text': text[:60], 'reply': reply[:60]})
        M['mem'][npc] = memall[-30:]
        print('记进了%s的记忆（共%d条）' % (npc, len(M['mem'][npc])))
    except Exception as e:
        print('记忆写入失败(不挡答话)：', str(e)[:60])
    print('%s答了：%s' % (npc, reply[:40]))

if replied:
    R['replies'].extend(replied)
    R['replies'] = R['replies'][-300:]
    M['heartbeat'] = {'lastRun': __import__('datetime').datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'), 'by': 'talk_reply'}   # v147心跳灯：答话也算管事的来过——灯跟着亮
    json.dump(M, open('villagers_memory.json', 'w'), ensure_ascii=False)   # 对话记忆落盘
json.dump(R, open('replies.json', 'w'), ensure_ascii=False)
json.dump([q for q in Q if q.get('id') in failed], open('talk_queue.json', 'w'), ensure_ascii=False)   # 成功的清掉，失败的留队
print('done', len(replied), 'failed', len(failed))
