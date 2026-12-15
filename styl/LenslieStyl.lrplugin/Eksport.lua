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
        f:static_text { title = 'Ucz program przy każdym eksporcie – bez klikania', font = '<system/bold>' },
        f:static_text { title = 'Ustawiasz to raz. Potem eksport gotowej sesji = program uczy się w tle.', width_in_chars = 58 },
      },
    },
    f:group_box {
      title = 'Raz, w oknie eksportu', fill_horizontal = 1,
      step('1', 'Otwórz eksport jak zwykle (Plik → Eksportuj) i kliknij po lewej swój preset eksportu dla par.'),
      step('2', 'Po lewej na dole, w „Akcje po eksporcie” (Post-Process Actions), rozwiń „Lenslie Styl”.'),
      step('3', 'Zaznacz „Lenslie Styl: ucz się po eksporcie” i kliknij „Wstaw” (Insert).'),
      step('4', 'Kliknij prawym przyciskiem swój preset → „Aktualizuj przy użyciu bieżących ustawień” (Update with Current Settings).'),
    },
    f:static_text { title = 'Gdy pierwszy raz zadziała, zobaczysz komunikat „Nauka po eksporcie działa” i to okno już się nie pokaże.', font = '<system/small>', width_in_chars = 62, height_in_lines = 2 },
  }
  local r = LrDialogs.presentModalDialog { title = 'Lenslie Styl', contents = view, actionVerb = 'Rozumiem', cancelVerb = 'Przypomnij później' }
  if r == 'ok' then prefs.exportHelpAt = os.time() + 3 * 24 * 3600 else prefs.exportHelpAt = os.time() + 24 * 3600 end
end

return E
