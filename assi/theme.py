"""Responsive terminal colors with foreground contrast checks."""
import os
from prompt_toolkit.styles import Style

FOREST = {
    'background':'#0b1511', 'text':'#d3e5d9', 'user':'#a9bdd6',
    'accent':'#69d79c', 'border':'#355f49', 'label':'#88d6a6',
    'muted':'#8ca797', 'warning':'#edc478', 'panel':'#14271d',
    'status':'#102219', 'status_text':'#a6cbb5', 'footer':'#1c3828',
    'footer_text':'#b9dfc7', 'dialog_text':'#ebfff0', 'shadow':'#09100c',
    'button':'#274a35', 'focus':'#83dca4', 'focus_text':'#0b1511',
    'radio':'#a1f0bd', 'scrollbar':'#426d53', 'selection':'#4b805e',
    'selection_text':'#ffffff',
}
DEFAULT = {
    'background':'#15161b', 'text':'#f3f1e9', 'user':'#a7c7ff',
    'accent':'#95b9ff', 'border':'#464951', 'label':'#f6f3eb',
    'muted':'#a7acb8', 'warning':'#ffc451', 'panel':'#24262f',
    'status':'#1c1e25', 'status_text':'#e0e3ed', 'footer':'#1c1e25',
    'footer_text':'#c3c6d0', 'dialog_text':'#faf9f5', 'shadow':'#0b0c10',
    'button':'#363a46', 'focus':'#285cd2', 'focus_text':'#ffffff',
    'radio':'#ffd05e', 'scrollbar':'#52596e', 'selection':'#345ba3',
    'selection_text':'#ffffff',
}
PAPER = {
    'background':'#f7f5ee', 'text':'#202129', 'user':'#1b4eaf',
    'accent':'#174eae', 'border':'#adb0b8', 'label':'#242631',
    'muted':'#575963', 'warning':'#ab3427', 'panel':'#ffffff',
    'status':'#eceae3', 'status_text':'#30313c', 'footer':'#eceae3',
    'footer_text':'#464955', 'dialog_text':'#191b24', 'shadow':'#c6c4bd',
    'button':'#e4e6ed', 'focus':'#204fc5', 'focus_text':'#ffffff',
    'radio':'#9e3020', 'scrollbar':'#9c9fab', 'selection':'#254a98',
    'selection_text':'#ffffff',
}

PALETTES = {"bauhaus": DEFAULT, "paper": PAPER, "forest": FOREST}


def surface(background, text):
    return f'bg:{background} {text}'


def style(p):
    def on(role, background):
        return legible(p[role], [p[background]])

    scene = surface(p['background'], on('text', 'background'))
    panel = f"bg:{p['panel']}"
    focus = surface(p['focus'], on('focus_text', 'focus')) + ' bold'
    selection = surface(p['selection'], on('selection_text', 'selection')) + ' noreverse'
    # Pure shapes have no semantic meaning. Every action has its own text.
    swatches = ('#ee452f', '#2253cf', '#f4b51b') if p == PAPER else ('#ff5949', '#5387ff', '#ffcc3e')
    if p not in (DEFAULT, PAPER):
        swatches = p['warning'], p['accent'], p['user']
    title = surface(p['background'], on('text', 'background')) + ' bold'
    return Style.from_dict({
        '':scene, 'body':scene, 'frame.border':p['border'], 'frame.label':on('label', 'background')+' bold',
        'user':on('user', 'background'), 'accent':on('accent', 'background')+' bold',
        'warning':on('warning', 'background'), 'muted':on('muted', 'background'),
        'input':surface(p['panel'],on('user', 'panel')), 'status':surface(p['status'],on('status_text', 'status')),
        'footer':surface(p['footer'],on('footer_text', 'footer')), 'dialog':panel,
        'brand':surface(p['status'],on('text','status'))+' bold',
        'tab.active':focus, 'action':focus, 'task.active':focus,
        'home.title':title, 'shape.word':on('text', 'background'),
        'paint.word':'bg:'+on('text', 'background'),
        'home.key':surface(p['background'],on('accent','background'))+' bold',
        'tile':surface(p['panel'],on('text','panel')),
        'tile.title':surface(p['panel'],on('text','panel'))+' bold',
        'tile.hint':surface(p['panel'],on('muted','panel')),
        'rail':surface(p['status'],on('status_text','status')),
        'rail.title':surface(p['status'],on('label','status'))+' bold',
        'rail.action':surface(p['status'],on('accent','status')),
        'rail.hint':surface(p['status'],on('muted','status')),
        'palette.query':surface(p['panel'],on('dialog_text','panel'))+' bold',
        **{'shape.'+key:ink for key,ink in zip(('red','blue','gold'), swatches)},
        **{'paint.'+key:'bg:'+ink for key,ink in zip(('red','blue','gold'), swatches)},
        'status.accent':surface(p['status'],on('accent','status'))+' bold',
        'status.warning':surface(p['status'],on('warning','status'))+' bold',
        'status.muted':surface(p['status'],on('muted','status')),
        'footer.key':surface(p['footer'],on('accent','footer'))+' bold',
        'composer':surface(p['panel'],on('muted','panel')),
        'composer.title':surface(p['panel'],on('label','panel'))+' bold',
        'composer.notice':surface(p['panel'],on('warning','panel'))+' bold',
        'input text-area.prompt':on('accent','panel')+' bold',
        'selected-text':selection,
        'inline-code':surface(p['panel'], on('dialog_text','panel')),
        'dialog.hint':surface(p['panel'],on('muted','panel')),
        'dialog.current':surface(p['panel'],on('accent','panel'))+' bold',
        'dialog.warning':surface(p['panel'],on('warning','panel'))+' bold',
        'dialog.selected':focus,
        'dialog.body':surface(p['panel'],on('text', 'panel')),
        'dialog.body text-area':surface(p['panel'],on('dialog_text', 'panel')),
        'dialog.body text-area last-line':'nounderline',
        'dialog.body frame.border':p['border'],
        'dialog.body frame.label':surface(p['panel'],on('label', 'panel'))+' bold',
        'dialog.body scrollbar.background':surface(p['panel'],p['scrollbar']),
        'dialog.body scrollbar.button':surface(p['scrollbar'],on('dialog_text', 'scrollbar')),
        'dialog.body shadow':f"bg:{p['shadow']}",
        'button':surface(p['button'],on('text', 'button')), 'button.focused':surface(p['focus'],on('focus_text', 'focus')),
        'radio-selected':on('radio', 'panel')+' bold', 'scrollbar.background':panel,
        'scrollbar.button':f"bg:{p['scrollbar']}",
        'completion-menu.completion':surface(p['footer'],on('text', 'footer')),
        'completion-menu.completion.current':selection,
        'completion-menu.meta.completion':surface(p['footer'],on('footer_text', 'footer')),
        'completion-menu.meta.completion.current':selection,
    })


def contrast(foreground, background):
    def luminance(color):
        rgb = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in rgb]
        return sum(c * weight for c, weight in zip(linear, (.2126, .7152, .0722)))
    low, high = sorted((luminance(foreground), luminance(background)))
    return (high + .05) / (low + .05)


def legible(text, backgrounds):
    def minimum(candidate):
        return min(contrast(candidate, bg) for bg in backgrounds)
    if minimum(text) >= 4.5:
        return text
    rgb = [int(text[i:i+2], 16) for i in (1, 3, 5)]
    for step in range(1, 21):
        shade = step / 20
        candidates = ['#' + ''.join(f'{round(c+(edge-c)*shade):02x}' for c in rgb) for edge in (0, 255)]
        best = max(candidates, key=minimum)
        if minimum(best) >= 4.5:
            return best
    # Surfaces with different lightness may share a mid-tone foreground.
    candidates = [f'#{n:02x}{n:02x}{n:02x}' for n in range(256)]
    best = max(candidates, key=minimum)
    if minimum(best) >= 4.5:
        return best
    # Keep the base foreground suited to the primary surface. The renderer
    # derives an independent readable tone for each secondary surface.
    return legible(text, backgrounds[:1])


def truecolor():
    from prompt_toolkit.output.color_depth import ColorDepth
    if os.environ.get('COLORTERM','').lower() in {'truecolor','24bit'}:
        return ColorDepth.TRUE_COLOR
    return None
