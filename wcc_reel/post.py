"""Facebook post text (title options, description, hashtags) for a game reel config."""
import re

import match as M

HASHTAGS = "#Chess #Gukesh #Sindarov #WorldChessChampionship #ChessReels"


def _n(k):
    return M.PLAYERS[k]["name"].title()


def _score_line(score):
    a, b = M.SCORE_ORDER
    return f"{_n(a)} {M.fmt_pts(score[a])} – {M.fmt_pts(score[b])} {_n(b)}"


def _bullets(cfg):
    bullets = []
    for e in cfg["events"]:
        k = e["kind"]
        if k == "long_think":
            bullets.append(f"⏱️ {_n(e['who'])} spent {e['minutes']} minutes on one move ({e['move']})")
        elif k == "time_trouble":
            c = e["clock"]
            left = f"{int(round(c))} seconds" if c < 60 else f"{int(c // 60)}:{int(c % 60):02d}"
            bullets.append(f"😰 Move {e['move'].split('.')[0]}: {_n(e['who'])} down to {left} on the clock")
        elif k == "sacrifice":
            bullets.append(f"⚡ {_n(e['who'])} sacrificed {e['what'].lower()} ({e['move']})")
        elif k == "queen_trade":
            bullets.append(f"♛ {_n(e['who'])} traded queens ({e['move']})")
        elif k in ("turning", "winning"):
            who = e.get("beneficiary", e.get("who"))
            bullets.append(f"📈 {e['move']}: the engine swings to {_n(who)} ({e['eval']})")
        elif k == "missed":
            bullets.append(f"😱 {e['move']}: {_n(e['who'])} lets the advantage slip")
        elif k == "promotion":
            bullets.append(f"👑 {_n(e['who'])} promotes a pawn ({e['move']})")
        elif k == "pawn_run":
            bullets.append(f"🏃 {_n(e['who'])}'s passed pawn runs ({e['move']})")
        elif k == "wins_material":
            bullets.append(f"♟️ {_n(e['who'])} wins material ({e['move']})")
    return bullets[:6]


def write_event(cfg):
    """Tournament round (event mode)."""
    s, ev, evc = cfg["summary"], M.EV, cfg.get("event_cards") or {}
    g = cfg["game"]
    label = cfg.get("label") or f"{M.LABEL_PREFIX.title()} {g}"
    event_name = ev.get("title", M.EVENT.title())
    w, b, win = s["white"], s["black"], s["winner"]
    after = s["score_after"]
    tt = [e for e in cfg["events"] if e["kind"] == "time_trouble"]
    champ = evc.get("champion")
    if win:
        lose = M.other(win)
        colour = "White" if win == w else "Black"
        win_tt = [e for e in tt if e["who"] == win]
        if champ and champ["key"] == win:
            what = "shares first place" if champ["l1"].startswith("SHARES") else "wins"
            hook = f"{_n(win).upper()} {what.upper()} IN {ev.get('short', 'THE EVENT').upper()}! 🏆"
            titles = [f"{_n(win)} Beats {_n(lose)} And {what.title()} In {ev.get('short', 'The Event').title()}! 🏆♟️",
                      f"Last Round Drama: {_n(win)} Beats {_n(lose)} With {colour}! 🔥",
                      f"{_n(lose)} vs {_n(win)}: {s['nmoves']} Moves, One Winner ⚔️"]
        elif win_tt:
            c = win_tt[0]["clock"]
            secs = f"{int(round(c))} SECONDS" if c < 60 else f"{int(c // 60)}:{int(c % 60):02d}"
            hook = f"{_n(win)} had only {secs} left on the clock… and still won. 😱"
            titles = [f"{_n(win)} Had {secs.title()} Left… And Still Beat {_n(lose)}! 😱♟️",
                      f"{event_name} {label}: {_n(win)} Survives The Clock 🔥",
                      f"{_n(win)} Beats {_n(lose)} In {label}! ⏱️"]
        else:
            hook = f"{_n(win).upper()} BEATS {_n(lose).upper()}! 🔥 With {colour}, in {s['nmoves']} moves."
            titles = [f"{_n(win)} Beats {_n(lose)} In {label} Of {event_name}! 🔥♟️",
                      f"{_n(lose)} vs {_n(win)}: {s['nmoves']} Moves, One Winner ⚔️",
                      f"{event_name}: {_n(win)} Wins With {colour}! 😱"]
        result_line = f"{_n(w)} (White) vs {_n(b)} (Black), {cfg['result']} in {s['nmoves']} moves"
    else:
        hook = f"{s['nmoves']} moves, no winner: {_n(w)} and {_n(b)} draw in {label}. 🤝"
        titles = [f"{label}: {_n(w)} vs {_n(b)} Ends In A Draw! 🤝♟️",
                  f"{event_name}: {s['nmoves']}-Move Battle, No Winner 😮",
                  f"{_n(w)} vs {_n(b)}: Honours Even In {label} 🔥"]
        result_line = f"{_n(w)} (White) vs {_n(b)} (Black), ½-½ in {s['nmoves']} moves"
    pts = f"Points: {_n(w)} {M.fmt_pts(after[w])}, {_n(b)} {M.fmt_pts(after[b])}"
    standing = "\n".join(x.capitalize() for x in (evc.get("line1"), evc.get("line2")) if x)
    for p_ in M.PLAYERS.values():
        standing = re.sub(rf"\b{re.escape(p_['name'].lower())}\b", p_["name"].title(), standing)
    standing = pts + (f"\n{standing}" if standing else "")
    if champ:
        cta = f"Type GG for {_n(champ['key'])}! 🏆👇"
    else:
        v = " ".join(evc.get("vote", ["WHO WINS", "?"])).replace("*", "").capitalize()
        cta = f"{v} 👇\nComment 1 for {M.PLAYERS[w]['name']}\nComment 2 for {M.PLAYERS[b]['name']}"
    follow = "Follow for more top chess ♟️" if s["state"]["rounds_left"] == 0 else f"Follow for {M.LABEL_PREFIX.title()} {g + 1} ♟️"
    where = f" ({ev['place']})" if ev.get("place") else ""
    credit = M.photo_credit([w, b])
    names = " ".join("#" + M.PLAYERS[k]["name"].title().replace("-", "").replace(" ", "") for k in (w, b))
    tags = f"#Chess {names} {M.HASHTAGS}"
    desc = "\n".join([hook, "", f"{event_name}, {label}{where}", result_line, ""] + _bullets(cfg)
                     + ["", standing, "", cta, "", follow, "", tags] + (["", credit] if credit else []))
    out = [f"# Facebook post: {event_name} {label}", "", "**Title (recommended)**", f"> {titles[0]}", "",
           "**2 more options:**"] + [f"- {t}" for t in titles[1:]] + [
        "", "**Description**", "```", desc, "```", "", f"**Hashtags:** {tags}", ""]
    return "\n".join(out)


def write_classic(cfg):
    """A famous old game (make.py --classic): no standings, where and when it was played instead."""
    import datetime
    s, ev, evc = cfg["summary"], M.EV, cfg.get("event_cards") or {}
    w, b, win = s["white"], s["black"], s["winner"]
    year, place, short = ev.get("year", ""), ev.get("place", ""), ev.get("short", "").title()
    nick = ev.get("title", "")
    ago = datetime.date.today().year - int(year) if str(year).isdigit() else 0
    if win:
        lose = M.other(win)
        colour = "White" if win == w else "Black"
        hook = f"{nick.upper()}! {_n(win)} beats {_n(lose)} with {colour}, {place} {year}. 🔥"
        titles = [f"{nick}: {_n(win)} vs {_n(lose)}, {year} ♟️🔥",
                  f"{_n(win)} Beats {_n(lose)} In {s['nmoves']} Moves ({place}, {year}) 😱",
                  f"Played {ago} Years Ago And Still Unbelievable: {_n(w)} vs {_n(b)} ♟️"]
        result_line = f"{_n(w)} (White) vs {_n(b)} (Black), {cfg['result']} in {s['nmoves']} moves"
    else:
        hook = f"{nick.upper()}: {_n(w)} and {_n(b)}, {place} {year}. 🤝"
        titles = [f"{nick}: {_n(w)} vs {_n(b)}, {year} ♟️",
                  f"{_n(w)} vs {_n(b)}: {s['nmoves']} Moves Of History ({place}, {year}) 🔥",
                  f"Played {ago} Years Ago: {_n(w)} vs {_n(b)} ♟️"]
        result_line = f"{_n(w)} (White) vs {_n(b)} (Black), ½-½ in {s['nmoves']} moves"
    v = " ".join(evc.get("vote", ["WHO WAS THE", "GREATER LEGEND?"])).replace("*", "").capitalize()
    cta = f"{v} 👇\nComment 1 for {_n(w)}\nComment 2 for {_n(b)}"
    credit = M.photo_credit([w, b])
    names = " ".join("#" + re.sub(r"[^A-Za-z]", "", M.PLAYERS[k]["name"].title()) for k in (w, b))
    tags = f"#Chess {names} {M.HASHTAGS}"
    desc = "\n".join([hook, "", f"{short}, {place}, {year}" + (f" ({ago} years ago)" if ago > 1 else ""),
                      result_line, ""] + _bullets(cfg)
                     + ["", cta, "", "Follow for a chess legend every day ♟️", "", tags] + (["", credit] if credit else []))
    out = [f"# Facebook post: {nick} ({year})", "", "**Title (recommended)**", f"> {titles[0]}", "",
           "**2 more options:**"] + [f"- {t}" for t in titles[1:]] + [
        "", "**Description**", "```", desc, "```", "", f"**Hashtags:** {tags}", ""]
    return "\n".join(out)


def write(cfg):
    if M.CLASSIC:
        return write_classic(cfg)
    if M.MODE == "event":
        return write_event(cfg)
    s = cfg["summary"]
    g = cfg["game"]
    label = cfg.get("label") or f"Game {g}"
    w, b = s["white"], s["black"]
    win = s["winner"]
    after = s["score_after"]
    st = s["state"]
    ev = {e["kind"]: e for e in cfg["events"]}
    tt = [e for e in cfg["events"] if e["kind"] == "time_trouble"]
    think = ev.get("long_think")

    # ---- headline facts
    if win:
        lose = M.other(win)
        colour = "White" if win == w else "Black"
        win_tt = [e for e in tt if e["who"] == win]
        if st["kind"] == "champion":
            hook = (f"{_n(win)} IS WORLD CHAMPION! 👑" if win == "S" else "GUKESH DEFENDS HIS WORLD TITLE! 👑")
            titles = [f"{_n(win)} Wins {label} And The World Championship! 👑♟️",
                      f"History in Geneva: {_n(win)} Clinches The 2026 World Title! 🏆",
                      f"{_n(win)} Beats {_n(lose)} In {label} To Become World Champion! 🔥"]
        elif win_tt:
            c = win_tt[0]["clock"]
            secs = f"{int(round(c))} SECONDS" if c < 60 else f"{int(c // 60)}:{int(c % 60):02d}"
            hook = f"{_n(win)} had only {secs} left on his clock… and he still won. 😱"
            titles = [f"{_n(win)} Had {secs.title()} Left… And Still Beat {_n(lose)}! 😱♟️",
                      f"Time Trouble Thriller: {_n(win)} Wins {label} Of The World Championship 🔥",
                      f"{_n(win)} Survives The Clock And Wins {label}! ⏱️"]
        else:
            before = {k: after[k] - (1 if k == win else 0) for k in after}
            if after[win] == after[lose]:
                verb = "LEVELS THE MATCH"
            elif before[win] < before[lose]:
                verb = "STRIKES BACK"
            elif before[win] == before[lose]:
                verb = "TAKES THE LEAD"
            else:
                verb = "EXTENDS HIS LEAD"
            hook = f"{_n(win).upper()} {verb}! 🔥 {_n(win)} beats {_n(lose)} with {colour} in {s['nmoves']} moves."
            titles = [f"{_n(win)} {verb.title()}! Wins {label} vs {_n(lose)} 🔥♟️",
                      f"World Championship {label}: {_n(win)} Beats {_n(lose)} With {colour}! 😱",
                      f"{s['nmoves']} Moves Of Pressure: {_n(win)} Wins {label}! ⚔️"]
        result_line = f"{_n(w)} (White) vs {_n(b)} (Black), {cfg['result']} in {s['nmoves']} moves"
    else:
        hook = f"{s['nmoves']} moves, no winner: {label} ends in a draw. 🤝"
        if st["kind"] == "champion":
            ch = st["champion"]
            hook = f"{_n(ch).upper()} IS WORLD CHAMPION! 👑 The draw in {label} is enough."
            titles = [f"{_n(ch)} Clinches The World Title With A Draw! 👑♟️",
                      f"It's Over: {_n(ch)} Is The 2026 World Chess Champion! 🏆",
                      f"{label} Drawn, And {_n(ch)} Takes The Crown! 🔥"]
        elif st["kind"] == "tiebreak":
            titles = ["World Championship Goes To TIEBREAKS! 😱♟️",
                      f"7–7! {label} Drawn, Tiebreaks Decide The Title 🔥",
                      "One Day To Decide The World Champion ⏱️"]
        else:
            titles = [f"{label}: {_n(w)} vs {_n(b)} Ends In A Draw! 🤝♟️",
                      f"World Championship {label}: {s['nmoves']}-Move Battle, No Winner 😮",
                      f"{_score_line(after)}: The Title Race Goes On! 🔥"]
        result_line = f"{_n(w)} (White) vs {_n(b)} (Black), ½-½ in {s['nmoves']} moves"

    # ---- key moments, in game order
    bullets = []
    for e in cfg["events"]:
        k = e["kind"]
        if k == "long_think":
            bullets.append(f"⏱️ {_n(e['who'])} spent {e['minutes']} minutes on one move ({e['move']})")
        elif k == "time_trouble":
            c = e["clock"]
            left = f"{int(round(c))} seconds" if c < 60 else f"{int(c // 60)}:{int(c % 60):02d}"
            bullets.append(f"😰 Move {e['move'].split('.')[0]}: {_n(e['who'])} down to {left} on the clock")
        elif k == "sacrifice":
            bullets.append(f"⚡ {_n(e['who'])} sacrificed {e['what'].lower()} ({e['move']})")
        elif k == "queen_trade":
            bullets.append(f"♛ {_n(e['who'])} traded queens ({e['move']})")
        elif k in ("turning", "winning"):
            who = e.get("beneficiary", e.get("who"))
            bullets.append(f"📈 {e['move']}: the engine swings to {_n(who)} ({e['eval']})")
        elif k == "missed":
            bullets.append(f"😱 {e['move']}: {_n(e['who'])} lets his advantage slip")
        elif k == "promotion":
            bullets.append(f"👑 {_n(e['who'])} promotes a pawn ({e['move']})")
        elif k == "pawn_run":
            bullets.append(f"🏃 {_n(e['who'])}'s passed pawn runs ({e['move']})")
        elif k == "wins_material":
            bullets.append(f"♟️ {_n(e['who'])} wins material ({e['move']})")
    bullets = bullets[:6]

    if st["kind"] == "champion":
        standing = f"Final score: {_score_line(after)}\n{_n(st['champion'])} reaches 7½ points and wins the title."
        cta = "Type GG for the champion! 👑👇"
        follow = "Follow for more top chess ♟️"
    elif st["kind"] == "tiebreak":
        standing = f"Match score: {_score_line(after)}\nLevel after 14 games: tiebreaks decide the World Champion."
        cta = "Who wins the tiebreaks? 👇\nComment 1 for SINDAROV\nComment 2 for GUKESH"
        follow = "Follow for the tiebreaks ♟️"
    else:
        left = st["games_left"]
        standing = (f"Match score: {_score_line(after)}\n{left} game{'s' if left != 1 else ''} left. "
                    f"First to 7½ points becomes World Champion.")
        cta = "Who wins the title? 👇\nComment 1 for SINDAROV\nComment 2 for GUKESH"
        follow = f"Follow for Game {g + 1} ♟️"

    desc = "\n".join([hook, "", f"World Chess Championship 2026, {label} (Geneva)", result_line, ""]
                     + bullets + ["", standing, "", cta, "", follow, "", HASHTAGS, "", M.PHOTO_CREDIT])
    out = [f"# Facebook post: WCC 2026 {label}", "", "**Title (recommended)**", f"> {titles[0]}", "",
           "**2 more options:**"] + [f"- {t}" for t in titles[1:]] + [
        "", "**Description**", "```", desc, "```", "", f"**5 hashtags:** {HASHTAGS}", ""]
    return "\n".join(out)
