-- Strona wtyczki w Menedżerze modułów zewnętrznych: logo, stan, wiedza programu, trafność, przyciski
local LrView = import 'LrView'
local LrTasks = import 'LrTasks'
local LrShell = import 'LrShell'
local LrPathUtils = import 'LrPathUtils'
local LrFileUtils = import 'LrFileUtils'
local W = require 'Wspolne'

local function history()
  local txt = LrFileUtils.readFile(LrPathUtils.child(W.app, 'historia.tsv')) or ''
  local rows = {}
  for line in txt:gmatch('[^\n]+') do
    local d, name, n, bez, ok = line:match('^([^\t]*)\t([^\t]*)\t([^\t]*)\t([^\t]*)\t([^\t]*)')
    if name then rows[#rows + 1] = name .. ' – ' .. ok .. '%' end
  end
  if #rows == 0 then return 'Pojawi się po pierwszej nauczonej sesji.' end
  local last = {}
  for i = math.max(1, #rows - 4), #rows do last[#last + 1] = rows[i] end
  return table.concat(last, '   ·   ')
end

return {
  sectionsForTopOfDialog = function(f, props)
    props.stan = 'Sprawdzam…'
    props.wiedza = '…'
    props.historia = history()
    LrTasks.startAsyncTask(function()
      local uv = LrFileUtils.exists(W.uv)
      local okRun, txt = false, ''
      if uv then okRun, txt = W.run('stats') end
      props.stan = uv and (okRun and '● Wszystko gotowe' or '● Program nie odpowiada – zobacz log.txt') or '● Składniki zainstalują się przy pierwszym użyciu'
      props.wiedza = okRun and (txt:gsub('%s+$', '')) or '–'
    end)
    local bind = LrView.bind
    return {
      {
        title = 'Lenslie Styl',
        bind_to_object = props,
        f:row {
          spacing = f:label_spacing(),
          f:picture { value = _PLUGIN:resourceId('logo.png') },
          f:column {
            f:static_text { title = 'Lenslie Styl ' .. W.version(), font = '<system/bold>' },
            f:static_text { title = bind 'stan', width_in_chars = 50 },
          },
        },
        f:separator { fill_horizontal = 1 },
        f:row { f:static_text { title = 'Program zna:', alignment = 'right', width = LrView.share 'lab' }, f:static_text { title = bind 'wiedza', width_in_chars = 50, height_in_lines = 2 } },
        f:row { f:static_text { title = 'Nauka po eksporcie:', alignment = 'right', width = LrView.share 'lab' }, f:static_text { title = (import 'LrPrefs').prefsForPlugin().exportOn and '✓ działa' or 'nie ustawiona – kliknij „Nauka po eksporcie”', width_in_chars = 50 } },
        f:row { f:static_text { title = 'Trafność na weselach:', alignment = 'right', width = LrView.share 'lab' }, f:static_text { title = bind 'historia', width_in_chars = 50, height_in_lines = 2 } },
        f:row {
          f:push_button { title = 'Sprawdź aktualizację', action = function() LrTasks.startAsyncTask(function() W.update(true) end) end },
          f:push_button { title = 'Nauka po eksporcie', action = function() LrTasks.startAsyncTask(function() require('Eksport').show(true) end) end },
          f:push_button { title = 'Instrukcja', action = function()
            local file = LrPathUtils.child(W.app, 'INSTRUKCJA.txt')
            if W.win then LrShell.openFilesInApp({ file }, 'C:\\Windows\\notepad.exe') else LrShell.openFilesInApp({ file }, '/System/Applications/TextEdit.app') end
          end },
          f:push_button { title = 'Wyślij dziennik', action = function() LrTasks.startAsyncTask(function() W.sendLog() end) end },
          f:push_button { title = 'Otwórz folder programu', action = function() LrShell.revealInShell(LrPathUtils.child(W.app, 'styl.py')) end },
        },
      },
    }
  end,
}
