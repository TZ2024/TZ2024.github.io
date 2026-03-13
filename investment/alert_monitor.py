#!/usr/bin/env python3
import json, pathlib, datetime

BASE = pathlib.Path('/Users/ting/.openclaw/workspace/investment')
DASH = BASE / 'site' / 'dashboard.json'
STATE = BASE / 'alert_state.json'


def load_json(p, default):
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def build_alerts(d):
    alerts = []
    us = d.get('us_open_risk', {}) or {}
    risk_tanks = d.get('risk_tanks', []) or []
    th = d.get('hard_thresholds', []) or []
    sig = d.get('signals', []) or []

    us_pct = float(us.get('open_risk_pct') or 0)
    us_status = str(us.get('status') or '').upper()
    if us_status == 'OVERLOAD' or us_pct > 10:
        alerts.append({
            'id': 'US_OPEN_RISK_OVER',
            'level': 'P1',
            'text': f"US开放风险超限：{us_pct:.2f}%（目标8%-10%），优先降高波动仓位。"
        })

    for t in risk_tanks:
        lvl = str(t.get('risk_level') or '').upper()
        if lvl == 'RED':
            alerts.append({
                'id': f"TANK_RED_{t.get('system','UNK')}",
                'level': 'P1',
                'text': f"{t.get('system','?')} 风险油箱 RED：已使用 {float(t.get('dd_used_pct') or 0):.2f}% ，暂停新增风险。"
            })

    singles = [x for x in th if x.get('metric') == 'Single' and str(x.get('status','')).upper() == 'RED']
    singles = sorted(singles, key=lambda x: float(x.get('value') or 0), reverse=True)
    if singles:
        top = singles[0]
        alerts.append({
            'id': f"SINGLE_RED_{top.get('market')}_{top.get('code')}",
            'level': 'P1',
            'text': f"单票超配 RED：{top.get('market')} {top.get('code')} {top.get('name','')} 占比 {float(top.get('value') or 0):.2f}% 。"
        })

    exec_buy = [x for x in sig if x.get('level') == 'BUY_ZONE' and x.get('final_action') == '执行']
    if exec_buy:
        top = exec_buy[0]
        alerts.append({
            'id': f"BUY_ZONE_EXEC_{top.get('market')}_{top.get('code')}",
            'level': 'P2',
            'text': f"可执行买点：{top.get('market')} {top.get('code')} {top.get('name','')}（仍需按仓位纪律分批）。"
        })

    divs = d.get('divergence_signals', []) or []
    bull = [x for x in divs if x.get('direction') == 'Bullish Divergence' and x.get('confidence') == 'high' and x.get('important_holding') and x.get('buy_candidate')]
    bull = sorted(bull, key=lambda x: abs(float(x.get('gap_chg') or 0)), reverse=True)
    if bull:
        top = bull[0]
        alerts.append({
            'id': f"BULL_DIV_HIGH_{top.get('market')}_{top.get('code')}",
            'level': 'P1',
            'text': f"高置信度看涨背离 / Buy Candidate：{top.get('market')} {top.get('code')} {top.get('name','')}；{top.get('summary','')}。"
        })

    bear = [x for x in divs if x.get('direction') == 'Bearish Divergence' and x.get('confidence') == 'high' and x.get('important_holding')]
    bear = sorted(bear, key=lambda x: abs(float(x.get('gap_chg') or 0)), reverse=True)
    if bear:
        top = bear[0]
        alerts.append({
            'id': f"BEAR_DIV_HIGH_{top.get('market')}_{top.get('code')}",
            'level': 'P2',
            'text': f"高置信度看跌背离：{top.get('market')} {top.get('code')} {top.get('name','')}；{top.get('summary','')}。"
        })

    return alerts


def dedupe(alerts, state):
    now = datetime.datetime.now().timestamp()
    ttl = 60 * 60
    sent = state.get('sent', {})
    out = []
    for a in alerts:
        k = a['id']
        ts = float(sent.get(k) or 0)
        if now - ts >= ttl:
            out.append(a)
            sent[k] = now
    state['sent'] = sent
    state['last_check'] = int(now)
    return out, state


def main():
    d = load_json(DASH, {})
    if not d:
        print('NO_DATA')
        return
    state = load_json(STATE, {'sent': {}, 'last_check': 0})
    alerts = build_alerts(d)
    to_send, new_state = dedupe(alerts, state)
    STATE.write_text(json.dumps(new_state, ensure_ascii=False, indent=2))

    payload = {
        'updated_at': d.get('updated_at'),
        'alerts': to_send,
        'all_alerts_now': alerts,
        'count': len(to_send)
    }
    print(json.dumps(payload, ensure_ascii=False))


if __name__ == '__main__':
    main()
