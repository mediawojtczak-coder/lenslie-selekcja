local W = require 'Wspolne'
-- Jednorazowa instrukcja: jak dodać naukę do presetu eksportu (potem każdy eksport uczy program sam)
local LrView = import 'LrView'
local LrDialogs = import 'LrDialogs'
local LrPrefs = import 'LrPrefs'

local E = {}

function E.show(force)
  local prefs = LrPrefs.prefsForPlugin()
  if prefs.exportOn and not force then return end
  local f = LrView.osFactory()
  local function step(n, t)
    return f:row { f:static_text { title = n, font = '<system/bold>', width_in_chars = 2 }, f:static_text { title = t, width_in_chars = 58, height_in_lines = 2 } }
  end
  local view = f:column {
    spacing = f:control_spacing(),
    f:row {
      spacing = f:label_spacing(),
      f:picture { value = _PLUGIN:resourceId('logo.png') },
      f:column {
        f:static_text { title = W.t('Ucz program przy każdym eksporcie – bez klikania', 'Learn on every export – no extra clicks'), font = '<system/bold>' },
        f:static_text { title = W.t('Ustawiasz to raz. Potem eksport gotowej sesji = program uczy się w tle.', 'Set it once. After that, exporting a finished wedding teaches Lenslie Styl in the background.'), width_in_chars = 58 },
      },
    },
    f:group_box {
      title = W.t('Raz, w oknie eksportu', 'Once, in the Export dialog'), fill_horizontal = 1,
      step('1', W.t('Otwórz eksport jak zwykle (File → Export) i kliknij po lewej swój preset eksportu dla par.', 'Open Export as usual (File → Export) and click the export preset you use for clients on the left.')),
      step('2', W.t('Po lewej na dole, w „Post-Process Actions”, rozwiń „Lenslie Styl”.', 'Bottom left, under “Post-Process Actions”, expand “Lenslie Styl”.')),
      step('3', W.t('Zaznacz „Lenslie Styl: Learn on Export” i kliknij „Insert”.', 'Select “Lenslie Styl: Learn on Export” and click “Insert”.')),
      step('4', W.t('Kliknij prawym przyciskiem swój preset → „Update with Current Settings”.', 'Right-click your preset → “Update with Current Settings”.')),
    },
    f:static_text { title = W.t('Gdy pierwszy raz zadziała, zobaczysz komunikat „Nauka po eksporcie działa” i to okno już się nie pokaże.', 'The first time it runs, you\'ll see “Learning on export works” and this window won\'t appear again.'), font = '<system/small>', width_in_chars = 62, height_in_lines = 2 },
  }
  local r = LrDialogs.presentModalDialog { title = 'Lenslie Styl', contents = view, actionVerb = W.t('Rozumiem', 'Got it'), cancelVerb = W.t('Przypomnij później', 'Remind me later') }
  if r == 'ok' then prefs.exportHelpAt = os.time() + 3 * 24 * 3600 else prefs.exportHelpAt = os.time() + 24 * 3600 end
end

return E
