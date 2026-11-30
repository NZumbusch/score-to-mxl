import re, sys
src, dst = sys.argv[1], sys.argv[2]
s = open(src, encoding='utf-8').read()
# variation -> (bpm, dotted, word)
T = {1:(69,0,'Adagio'),2:(144,0,None),3:(163,0,None),4:(161,0,None),5:(135,0,None),6:(182,0,None),
     7:(168,1,None),8:(174,1,None),9:(126,0,None),10:(62,0,None),11:(142,1,None),12:(104,0,None),
     13:(143,0,None),14:(150,1,None),15:(130,0,None),16:(142,0,None),17:(106,1,None),18:(126,0,None)}
a = s.index('<part id="P1">'); b = s.index('</part>', a)
p1 = s[a:b]
# remove the old standalone <sound tempo> and the plain-text "Adaggio"
p1, n1 = re.subn(r'\s*<sound tempo="[^"]*"/>', '', p1)
p1, n2 = re.subn(r'\s*<backup>\s*<duration>2</duration>\s*</backup>\s*<direction placement="above">\s*<direction-type>\s*<words[^>]*>Adaggio</words>\s*</direction-type>\s*<staff>1</staff>\s*</direction>\s*<forward>\s*<duration>2</duration>\s*</forward>', '', p1)
assert n1 == 2 and n2 == 1, (n1, n2)
def metro(bpm, dotted):
    return ('<direction-type><metronome parentheses="no"><beat-unit>quarter</beat-unit>'
            + ('<beat-unit-dot/>' if dotted else '') + f'<per-minute>{bpm}</per-minute></metronome></direction-type>')
for v, (bpm, dot, word) in T.items():
    mnum = (v - 1) * 16 + 1
    q = bpm * 1.5 if dot else bpm
    snd = f'<sound tempo="{q:g}"/>'
    m = re.search(r'<measure number="%d"[^>]*>' % mnum, p1)
    end = p1.index('</measure>', m.end())
    meas = p1[m.end():end]
    # rehearsal direction of this variation
    r = re.search(r'(<direction placement="above" directive="yes" system="only-top">)(.*?)(\s*<staff>1</staff>\s*</direction>)', meas, re.S)
    assert r and 'rehearsal' in r.group(2), v
    body = r.group(2)
    if word:
        body += f'<direction-type><words font-weight="bold">{word}</words></direction-type>'
    body += metro(bpm, dot)
    new = r.group(1) + body + r.group(3).replace('</direction>', snd + '</direction>')
    meas = meas[:r.start()] + new + meas[r.end():]
    p1 = p1[:m.end()] + meas + p1[end:]
s = s[:a] + p1 + s[b:]
open(dst, 'w', encoding='utf-8').write(s)
