"""Export the retained O/X rosters as a self-contained HTML file."""

from base64 import b64encode
from html import escape
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

from .datas import cached_icon, download_icons, ex_equipment_icons, find_icon_pack, icon_codes, role_label, talent_label
from .roster import TEAM_SIZE, lineup_combo, lineup_order
from .savefile import _role_mastery, object_fields


def _icons(units, log):
    icons = {}
    for unit in units:
        path = cached_icon(unit)
        if path is not None:
            icons[unit] = path.read_bytes()
    pack = find_icon_pack(Path(__file__).parent, Path(__file__).resolve().parents[2],
                          Path(sys.executable).parent, Path.cwd())
    if pack is not None and len(icons) < len(units):
        try:
            with ZipFile(pack) as archive:
                members = {Path(item.filename).name: item for item in archive.infolist() if not item.is_dir()}
                for unit in units - icons.keys():
                    for code in icon_codes(unit):
                        member = members.get(f"{code}.webp")
                        if member is not None:
                            icons[unit] = archive.read(member)
                            break
        except (OSError, BadZipFile) as exc:
            log(f"读取阵容网页图标包失败：{exc}")
    missing = units - icons.keys()
    if missing:
        download_icons(sorted(missing), log=log)
        for unit in missing:
            path = cached_icon(unit)
            if path is not None:
                icons[unit] = path.read_bytes()
    if len(icons) < len(units):
        log(f"阵容网页有 {len(units) - len(icons)} 个头像不可用，已使用角色名称占位。")
    return icons


def _attribute_summary(group: dict) -> str:
    def levels(key, label):
        values = object_fields(group.get(key, {}), key)
        return "、".join(f"{label(str(node))} {level}" for node, level in values.items()) or "未设置"

    roles = {}
    for key, (slot, enhancement) in sorted(_role_mastery(group.get("roleMastery", {})).items()):
        if key.isdigit() and 10101 <= int(key) <= 10899:
            name = role_label((int(key) - 10000) // 100)
        else:
            name = f"编号 {key}"
        roles.setdefault(name, []).append(f"{slot}.{enhancement}")

    cards = [
        ("大师技能", levels("teamSkill", lambda node: f"节点 {node} · 等级")),
        ("属性技能", levels("talentSkill", lambda node: f"节点 {node} · 等级")),
        ("属性等级", levels("talentLevel", lambda key: (talent_label(int(key)) if key.isdigit() else "") or key)),
    ]
    html = "".join(f"<div><dt>{title}</dt><dd>{escape(value)}</dd></div>" for title, value in cards)
    mastery = "".join(f"<div><strong>{escape(role)}</strong> {'/'.join(values)}</div>"
                      for role, values in roles.items())
    return (f'<dl class="attributes">{html}</dl><section class="mastery">'
            f'<h2>职阶专精</h2><div class="mastery-values">{mastery or "未设置"}</div></section>')


def write_roster_web(path: Path, save, teams, names, *, log=print) -> bool:
    if not teams or any(row.get("search") or row.get("teams") or
                        len(row.get("team") or ()) != TEAM_SIZE or
                        len(row.get("toggles") or ()) != TEAM_SIZE for row in teams):
        return False

    units = {int(unit) for row in teams for unit in row["team"]}
    icons = _icons(units, log)
    equipment = ex_equipment_icons(
        {item for row in teams for slots in row.get("ex_equipment", ()) for item in slots if type(item) is int},
        log=log,
    )
    labels = {unit: escape(str(save.names.get(unit) or names.get(unit) or f"角色 {unit}")) for unit in units}
    boss = escape(save.boss_name or (f"Boss {save.enemy_ids[0]}" if save.enemy_ids else "Boss"))
    attributes = _attribute_summary(save.group)
    filters = "".join(f'<label><input type="checkbox" value="{unit}"> {labels[unit]}</label>'
                      for unit in sorted(units, key=lambda unit: labels[unit]))
    assets = "\n".join(f'.unit-{unit} {{ background-image: url(data:image/webp;base64,{b64encode(icon).decode("ascii")}); }}'
                       for unit, icon in icons.items())
    assets += "\n".join(f'.ex-{item} {{ background-image: url(data:image/webp;base64,{b64encode(icon).decode("ascii")}); }}'
                        for item, icon in equipment.items())

    rows = []
    for rank, row in enumerate(sorted(teams, key=lambda row: -int(row["damage"])), start=1):
        order = lineup_order(row["team"])[::-1]
        combo = lineup_combo(row["team"], row["toggles"])[::-1]
        gear = dict(zip(map(int, row["team"]), row.get("ex_equipment") or ()))
        players = []
        for unit, flag in zip(order, combo):
            label = labels[unit]
            fallback = "" if unit in icons else label
            mode = "SET" if flag == "O" else "AUTO"
            badges = "".join(
                f'<span class="ex-icon ex-{item}" role="img" aria-label="{slot} {item}" title="{slot} {item}"></span>'
                for slot, item in zip(("武器", "防具", "饰品"), gear.get(unit, ())) if item in equipment
            )
            players.append(f'<div class="player"><div class="avatar unit-{unit}" role="img" '
                           f'aria-label="{label}" title="{label}">{fallback}</div>'
                           f'<div class="ex-icons">{badges}</div>'
                           f'<span class="operation {flag}" title="{mode}">{flag}</span></div>')
        members = " ".join(map(str, order))
        rows.append(f'<li data-units="{members}"><span class="rank">{rank}</span>'
                    f'<div class="team">{"".join(players)}</div>'
                    f'<strong class="damage">{int(row["damage"]):,}</strong></li>')

    content = f'''<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{boss} · 阵容结果</title>
<style>
* {{ box-sizing: border-box; }}
:root {{ color-scheme: light; --ink: #242b36; --muted: #697383; --line: #dce2e8; --paper: #fff;
         --canvas: #f4f6f8; --accent: #356b62; }}
body {{ margin: 0; background: var(--canvas); color: var(--ink); font: 15px/1.5 "Microsoft YaHei UI", "Microsoft YaHei", sans-serif; }}
main {{ width: min(100% - 32px, 1180px); margin: 32px auto; }}
header {{ padding: 4px 0 20px; border-bottom: 1px solid var(--line); }}
header > span {{ color: var(--muted); font-size: 12px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; }}
h1 {{ margin: 3px 0 0; font-size: clamp(24px, 4vw, 32px); line-height: 1.2; letter-spacing: -.025em; }}
details {{ margin: 18px 0; padding: 14px 16px; background: var(--paper); border: 1px solid var(--line); border-radius: 10px; }}
summary {{ cursor: pointer; font-weight: 700; }}
summary:focus-visible, button:focus-visible, input:focus-visible, .filters label:focus-within {{ outline: 3px solid #9cc9bf; outline-offset: 2px; }}
.attributes {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 230px), 1fr)); gap: 10px; margin: 18px 0 0; }}
.attributes > div {{ min-width: 0; padding: 12px 14px; background: var(--paper); border: 1px solid var(--line); border-radius: 9px; }}
.attributes dt {{ color: var(--muted); font-size: 12px; font-weight: 700; }}
.attributes dd {{ margin: 4px 0 0; overflow-wrap: anywhere; }}
.mastery {{ margin: 10px 0 0; padding: 12px 14px; background: var(--paper); border: 1px solid var(--line); border-radius: 9px; }}
.mastery h2 {{ margin: 0; font-size: 13px; }}
.mastery-values {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 6px 18px; padding-top: 8px; color: var(--muted); }}
.filters {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0; }}
.filters label {{ display: inline-flex; align-items: center; gap: 6px; padding: 5px 9px; background: #f7f9fa; border: 1px solid var(--line); border-radius: 6px; cursor: pointer; }}
.filters input {{ margin: 0; accent-color: var(--accent); }}
button {{ padding: 6px 10px; color: var(--ink); font: inherit; background: var(--paper); border: 1px solid var(--line); border-radius: 6px; cursor: pointer; }}
button:hover {{ background: #f4f7f7; border-color: #aebdbb; }}
.meta {{ display: flex; align-items: center; justify-content: space-between; gap: 8px; margin: 24px 0 10px; color: var(--muted); font-size: 13px; }}
#count {{ color: var(--ink); font-weight: 700; }}
.image-export {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 20px 0 8px; }}
.image-export label {{ color: var(--muted); font-size: 13px; }}
.image-export input {{ width: 6em; padding: 6px 8px; color: var(--ink); font: inherit; border: 1px solid var(--line); border-radius: 6px; }}
.image-export button {{ color: #fff; background: var(--accent); border-color: var(--accent); }}
.image-export button:hover {{ background: #28584f; }}
#export-status {{ color: var(--muted); font-size: 12px; }}
ol {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; padding: 0; list-style: none; }}
li {{ min-width: 0; padding: 10px 12px; background: var(--paper); border: 1px solid var(--line); border-radius: 9px; }}
li:not([hidden]) {{ display: grid; grid-template-columns: 28px minmax(0, 1fr) max-content; align-items: center; gap: 10px; }}
.rank, .damage {{ font-variant-numeric: tabular-nums; }}
.rank {{ color: var(--muted); text-align: center; font-size: 13px; font-weight: 700; }}
.team {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: clamp(4px, 1vw, 10px); }}
.player {{ min-width: 0; text-align: center; }}
.ex-icons {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); aspect-ratio: 3; }}
.ex-icon {{ aspect-ratio: 1; background: center / contain no-repeat; }}
.avatar {{ display: grid; place-items: center; aspect-ratio: 1; overflow-wrap: anywhere; overflow: hidden;
          background: #edf1f3 center / cover; border: 1px solid #e6eaed; border-radius: 7px; font-size: 12px; }}
.operation {{ display: inline-block; min-width: 22px; margin-top: 4px; padding: 1px 5px; border-radius: 4px; font-size: 11px; font-weight: 800; }}
.O {{ color: #236252; background: #e8f3ef; }} .X {{ color: #7b5260; background: #f5edf0; }}
.damage {{ padding-left: 10px; border-left: 1px solid var(--line); font-size: 16px; font-weight: 750; white-space: nowrap; }}
#empty {{ padding: 22px; color: var(--muted); text-align: center; background: var(--paper); border: 1px dashed var(--line); border-radius: 9px; }}
@media (max-width: 760px) {{ main {{ margin: 20px auto; }} ol {{ grid-template-columns: minmax(0, 1fr); }} }}
@media (max-width: 420px) {{
  main {{ width: min(100% - 20px, 1180px); margin: 12px auto; }}
  li {{ padding: 8px; }}
  li:not([hidden]) {{ grid-template-columns: 22px minmax(0, 1fr); gap: 7px; }}
  .damage {{ grid-column: 2; justify-self: end; margin-top: 4px; padding-left: 0; border: 0; }}
}}
footer {{ margin-top: 22px; color: var(--muted); font-size: 12px; }}
{assets}
</style>
<main>
  <header><span>Boss</span><h1>{boss}</h1></header>
  <details><summary>按角色筛选</summary><div class="filters">{filters}</div>
  <button type="button" id="clear">清空筛选</button></details>
  {attributes}
  <section class="image-export" aria-label="生成阵容图片">
    <label for="image-count">导出排名前</label>
    <input id="image-count" type="number" min="1" max="{len(rows)}" value="{min(10, len(rows))}">
    <span>支阵容</span>
    <button type="button" id="export-image">生成图片</button>
    <span class="export-hint">按完整排名导出，不受角色筛选影响</span>
    <span id="export-status" role="status" aria-live="polite"></span>
  </section>
  <div class="meta"><output id="count" aria-live="polite">{len(rows)} 支阵容</output><span>O = SET · X = AUTO</span></div>
  <p id="empty" hidden>没有包含全部所选角色的阵容。</p>
  <ol>{''.join(rows)}</ol>
  <footer>角色图标来源 wthee.xyz。游戏素材版权归 Cygames，仅供个人研究使用。</footer>
</main>
<script>
const inputs = Array.from(document.querySelectorAll('.filters input'));
const rows = Array.from(document.querySelectorAll('[data-units]'), row => [row, row.dataset.units.split(' ')]);
function filterRows() {{
  const selected = inputs.filter(input => input.checked).map(input => input.value);
  let visible = 0;
  for (const [row, units] of rows) {{
    row.hidden = !selected.every(unit => units.includes(unit));
    if (!row.hidden) visible++;
  }}
  document.getElementById('count').textContent = `${{visible}} / ${{rows.length}} 支阵容`;
  document.getElementById('empty').hidden = visible !== 0;
}}
for (const input of inputs) input.addEventListener('change', filterRows);
document.getElementById('clear').addEventListener('click', () => {{
  for (const input of inputs) input.checked = false;
  filterRows();
}});
filterRows();
const imageCount = document.getElementById('image-count');
const exportStatus = document.getElementById('export-status');
function cssImage(element) {{
  const background = getComputedStyle(element).backgroundImage;
  if (!background.startsWith('url(')) return Promise.resolve(null);
  const source = background.slice(4, -1).replace(/^["']|["']$/g, '');
  return new Promise(resolve => {{
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => resolve(null);
    image.src = source;
  }});
}}
function drawWrapped(ctx, text, x, y, width, lineHeight, maxLines=4) {{
  const words = Array.from(String(text));
  let line = '', lines = [];
  for (const char of words) {{
    const next = line + char;
    if (line && ctx.measureText(next).width > width) {{ lines.push(line); line = char; }}
    else line = next;
  }}
  if (line) lines.push(line);
  if (lines.length > maxLines) {{
    lines = lines.slice(0, maxLines);
    let last = lines[maxLines - 1];
    while (last && ctx.measureText(last + '…').width > width) last = last.slice(0, -1);
    lines[maxLines - 1] = last + '…';
  }}
  lines.forEach((value, index) => ctx.fillText(value, x, y + index * lineHeight));
  return lines.length;
}}
async function exportImage() {{
  const total = rows.length;
  const amount = Math.max(1, Math.min(total, Number.parseInt(imageCount.value, 10) || 1));
  imageCount.value = amount;
  const selected = rows.slice(0, amount);
  const button = document.getElementById('export-image');
  button.disabled = true;
  exportStatus.textContent = '正在生成图片…';
  try {{
    const cardData = await Promise.all(selected.map(async ([row]) => {{
      const players = await Promise.all(Array.from(row.querySelectorAll('.player'), async player => ({{
        avatar: await cssImage(player.querySelector('.avatar')),
        fallback: player.querySelector('.avatar').textContent.trim(),
        gear: await Promise.all(Array.from(player.querySelectorAll('.ex-icon'), cssImage)),
        operation: player.querySelector('.operation').textContent.trim(),
      }})));
      return {{ rank: row.querySelector('.rank').textContent.trim(), damage: row.querySelector('.damage').textContent.trim(), players }};
    }}));
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d');
    const width = 1600, margin = 36, gap = 20, cardHeight = 160, rowGap = 16;
    const columns = 2, cardWidth = (width - margin * 2 - gap) / columns;
    const attributeCards = Array.from(document.querySelectorAll('.attributes > div'), card => ({{
      title: card.querySelector('dt').textContent.trim(), value: card.querySelector('dd').textContent.trim(),
    }}));
    const masteryBox = document.querySelector('.mastery-values');
    const mastery = masteryBox ? Array.from(masteryBox.children, item => item.textContent.trim()) : [];
    if (masteryBox && !mastery.length && masteryBox.textContent.trim()) mastery.push(masteryBox.textContent.trim());
    const attributeHeight = 116, masteryHeight = mastery.length ? 150 : 0;
    const infoGap = 12, sectionGap = 24, resultHeaderHeight = 44;
    const teamRows = Math.ceil(cardData.length / columns);
    const height = margin + attributeHeight + infoGap + masteryHeight + sectionGap + resultHeaderHeight
      + teamRows * cardHeight + Math.max(0, teamRows - 1) * rowGap + margin;
    canvas.width = width; canvas.height = height;
    ctx.fillStyle = '#f4f6f8'; ctx.fillRect(0, 0, width, height);
    const rounded = (x, y, w, h, radius, fill, stroke) => {{
      ctx.beginPath(); ctx.roundRect(x, y, w, h, radius); ctx.fillStyle = fill; ctx.fill();
      if (stroke) {{ ctx.strokeStyle = stroke; ctx.lineWidth = 1; ctx.stroke(); }}
    }};
    const line = '#dce2e8', paper = '#fff', ink = '#242b36', muted = '#697383';
    const attributeGap = 12, attributeWidth = (width - margin * 2 - attributeGap * 2) / 3;
    attributeCards.forEach((card, index) => {{
      const x = margin + index * (attributeWidth + attributeGap), y = margin;
      rounded(x, y, attributeWidth, attributeHeight, 10, paper, line);
      ctx.fillStyle = muted; ctx.font = '600 18px "Microsoft YaHei", sans-serif';
      ctx.fillText(card.title, x + 24, y + 32);
      ctx.fillStyle = ink; ctx.font = '20px "Microsoft YaHei", sans-serif';
      drawWrapped(ctx, card.value, x + 24, y + 64, attributeWidth - 48, 27, 2);
    }});
    let y = margin + attributeHeight + infoGap;
    if (mastery.length) {{
      rounded(margin, y, width - margin * 2, masteryHeight, 10, paper, line);
      ctx.fillStyle = ink; ctx.font = '600 18px "Microsoft YaHei", sans-serif';
      ctx.fillText('职阶专精', margin + 24, y + 31);
      const cols = 3, colGap = 18, innerWidth = width - margin * 2 - 48;
      const colWidth = (innerWidth - colGap * (cols - 1)) / cols;
      ctx.fillStyle = '#586779'; ctx.font = '19px "Microsoft YaHei", sans-serif';
      mastery.forEach((value, index) => {{
        const col = index % cols, row = Math.floor(index / cols);
        drawWrapped(ctx, value, margin + 24 + col * (colWidth + colGap), y + 62 + row * 32, colWidth, 24, 1);
      }});
      y += masteryHeight + sectionGap;
    }} else y += sectionGap;
    ctx.fillStyle = ink; ctx.font = '700 20px "Microsoft YaHei", sans-serif';
    ctx.fillText(`${{amount}} / ${{total}} 支阵容`, margin, y + 24);
    ctx.fillStyle = '#657b91'; ctx.font = '18px "Microsoft YaHei", sans-serif';
    ctx.textAlign = 'right'; ctx.fillText('O = SET · X = AUTO', width - margin, y + 24); ctx.textAlign = 'left';
    y += resultHeaderHeight;
    for (let index = 0; index < cardData.length; index++) {{
      const data = cardData[index], col = index % columns, rowIndex = Math.floor(index / columns);
      const x = margin + col * (cardWidth + gap), top = y + rowIndex * (cardHeight + rowGap);
      rounded(x, top, cardWidth, cardHeight, 10, paper, line);
      ctx.fillStyle = muted; ctx.font = '700 19px "Microsoft YaHei", sans-serif';
      ctx.textAlign = 'center'; ctx.fillText(data.rank, x + 26, top + 83); ctx.textAlign = 'left';
      const teamLeft = x + 52, damageWidth = 190, teamWidth = cardWidth - 52 - damageWidth - 16;
      const cellWidth = teamWidth / 5, avatarSize = Math.min(78, cellWidth - 10), avatarY = top + 18;
      for (let member = 0; member < data.players.length; member++) {{
        const player = data.players[member], cellX = teamLeft + member * cellWidth;
        const avatarX = cellX + (cellWidth - avatarSize) / 2;
        rounded(avatarX, avatarY, avatarSize, avatarSize, 8, '#edf1f3', '#e6eaed');
        if (player.avatar) ctx.drawImage(player.avatar, avatarX + 1, avatarY + 1, avatarSize - 2, avatarSize - 2);
        else {{ ctx.fillStyle = ink; ctx.font = '13px "Microsoft YaHei", sans-serif'; ctx.textAlign = 'center';
          drawWrapped(ctx, player.fallback, avatarX + 5, avatarY + avatarSize / 2, avatarSize - 10, 17, 3); ctx.textAlign = 'left'; }}
        const gearSize = 20, gearY = avatarY + avatarSize + 4;
        player.gear.forEach((image, gearIndex) => {{
          if (image) ctx.drawImage(image, cellX + (cellWidth - gearSize * 3) / 2 + gearIndex * gearSize, gearY, gearSize, gearSize);
        }});
        const isSet = player.operation === 'O', badgeW = 26, badgeH = 22;
        rounded(cellX + (cellWidth - badgeW) / 2, gearY + gearSize + 5, badgeW, badgeH, 5,
          isSet ? '#e8f3ef' : '#f5edf0');
        ctx.fillStyle = isSet ? '#236252' : '#7b5260'; ctx.font = '800 15px "Microsoft YaHei", sans-serif';
        ctx.textAlign = 'center'; ctx.fillText(player.operation, cellX + cellWidth / 2, gearY + gearSize + 21); ctx.textAlign = 'left';
      }}
      const damageX = x + cardWidth - damageWidth + 6;
      ctx.beginPath(); ctx.moveTo(damageX - 10, top + 32); ctx.lineTo(damageX - 10, top + cardHeight - 32);
      ctx.strokeStyle = line; ctx.lineWidth = 1; ctx.stroke();
      ctx.fillStyle = ink; ctx.font = '700 25px "Microsoft YaHei", sans-serif'; ctx.textAlign = 'right';
      ctx.fillText(data.damage, x + cardWidth - 18, top + 88); ctx.textAlign = 'left';
    }}
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
    if (!blob) throw new Error('PNG 编码失败');
    const url = URL.createObjectURL(blob), link = document.createElement('a');
    link.href = url; link.download = `阵容结果-前${{amount}}队.png`; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    exportStatus.textContent = '图片已生成';
  }} catch (error) {{
    console.error(error);
    exportStatus.textContent = '生成失败，请重试';
  }} finally {{ button.disabled = false; }}
}}
document.getElementById('export-image').addEventListener('click', exportImage);
</script></html>
'''
    temporary = path.with_suffix(".html.tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)
    return True
