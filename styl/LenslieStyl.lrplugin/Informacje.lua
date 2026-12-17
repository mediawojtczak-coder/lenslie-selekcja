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
  if #rows == 0 then return W.t('Pojawi się po pierwszej nauczonej sesji.', 'Appears after the first wedding it learns from.') end
  local last = {}
  for i = math.max(1, #rows - 4), #rows do last[#last + 1] = rows[i] end
  return table.concat(last, '   ·   ')
end

return {
  sectionsForTopOfDialog = function(f, props)
    props.stan = W.t('Sprawdzam…', 'Checking…')
    props.wiedza = '…'
    props.historia = history()
    props.konto = '…'
    LrTasks.startAsyncTask(function()
      local uv = LrFileUtils.exists(W.uv)
      local okRun, txt = false, ''
      if uv then okRun, txt = W.run('stats') end
      if uv then
        local st, email = require('Licencja').state()
        local opis = { ok = W.t('✓ aktywny', '✓ active'), brak_stylu = W.t('bez Lenslie Styl – kliknij „Konto”', 'Lenslie Styl not active – click “Account”'),
          brak_select = W.t('Lenslie Select nieaktywny', 'Lenslie Select not active'), login = W.t('niezalogowany – kliknij „Konto”', 'signed out – click “Account”'), wylogowany = W.t('wylogowany (konto użyte na innym komputerze)', 'signed out (account used on another computer)'),
          offline = W.t('brak połączenia', 'offline') }
        props.konto = (email ~= '' and (email .. ' · ') or '') .. (opis[st] or st)
      end
      props.stan = uv and (okRun and W.t('● Wszystko gotowe', '● All set') or W.t('● Program nie odpowiada – zobacz log.txt', '● Not responding – click “Send log”')) or W.t('● Składniki zainstalują się przy pierwszym użyciu', '● Components will install on first use')
      props.wiedza = okRun and (txt:gsub('%s+$', '')) or '–'
    end)
    local bind = LrView.bind
    local LrPrefs = import 'LrPrefs'
    props.lang = LrPrefs.prefsForPlugin().lang or 'auto'
    props:addObserver('lang', function(_, _, v) LrPrefs.prefsForPlugin().lang = (v ~= 'auto') and v or nil end)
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
        f:row { f:static_text { title = W.t('Program zna:', 'Learned so far:'), alignment = 'right', width = LrView.share 'lab' }, f:static_text { title = bind 'wiedza', width_in_chars = 50, height_in_lines = 2 } },
        f:row { f:static_text { title = W.t('Konto:', 'Account:'), alignment = 'right', width = LrView.share 'lab' }, f:static_text { title = bind 'konto', width_in_chars = 50 },
          f:push_button { title = W.t('Konto', 'Account'), action = function() LrTasks.startAsyncTask(function()
            if require('Licencja').ok() then (import 'LrDialogs').message('Lenslie Styl', W.t('Lenslie Styl jest aktywny na tym komputerze.', 'Lenslie Styl is active on this computer.'), 'info') end
          end) end } },
        f:row { f:static_text { title = W.t('Nauka po eksporcie:', 'Learn on export:'), alignment = 'right', width = LrView.share 'lab' }, f:static_text { title = (import 'LrPrefs').prefsForPlugin().exportOn and W.t('✓ działa', '✓ on') or W.t('nie ustawiona – kliknij „Nauka po eksporcie”', 'not set – click “Learn on export”'), width_in_chars = 50 } },
        f:row { f:static_text { title = W.t('Trafność na weselach:', 'Hit rate per wedding:'), alignment = 'right', width = LrView.share 'lab' }, f:static_text { title = bind 'historia', width_in_chars = 50, height_in_lines = 2 } },
        f:row {
          f:static_text { title = W.t('Język:', 'Language:'), alignment = 'right', width = LrView.share 'lab' },
          f:popup_menu { value = bind 'lang', items = { { title = W.t('jak system', 'System default'), value = 'auto' }, { title = 'Polski', value = 'pl' }, { title = 'English', value = 'en' } } },
          f:static_text { title = W.t('(okna zmienią się od następnego otwarcia)', '(applies to the next window you open)'), font = '<system/small>' },
        },
        f:row {
          f:push_button { title = W.t('Sprawdź aktualizację', 'Check for update'), action = function() LrTasks.startAsyncTask(function() W.update(true) end) end },
          f:push_button { title = W.t('Nauka po eksporcie', 'Learn on export'), action = function() LrTasks.startAsyncTask(function() require('Eksport').show(true) end) end },
          f:push_button { title = W.t('Instrukcja', 'Guide'), action = function()
            local file = LrPathUtils.child(W.app, W.t('INSTRUKCJA.txt', 'INSTRUCTIONS.txt'))
            if W.win then LrShell.openFilesInApp({ file }, 'C:\\Windows\\notepad.exe') else LrShell.openFilesInApp({ file }, '/System/Applications/TextEdit.app') end
          end },
          f:push_button { title = W.t('Wyślij dziennik', 'Send log'), action = function() LrTasks.startAsyncTask(function() W.sendLog() end) end },
          f:push_button { title = W.t('Otwórz folder programu', 'Open program folder'), action = function() LrShell.revealInShell(LrPathUtils.child(W.app, 'styl.py')) end },
        },
      },
    }
  end,
}
