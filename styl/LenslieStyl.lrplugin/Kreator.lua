-- Kreator pierwszej nauki: zaznaczasz 2–3 gotowe wesela z katalogu, program uczy się w tle i mówi, ile by trafił.
local LrTasks = import 'LrTasks'
local LrApplication = import 'LrApplication'
local LrDialogs = import 'LrDialogs'
local LrView = import 'LrView'
local LrBinding = import 'LrBinding'
local LrFunctionContext = import 'LrFunctionContext'
local LrProgressScope = import 'LrProgressScope'
local LrPrefs = import 'LrPrefs'
local W = require 'Wspolne'

local K = {}

-- foldery z katalogu, w których jest sporo zdjęć (kandydaci na „gotowe wesela”)
local function folders(catalog)
  local out = {}
  local function walk(list, depth)
    for _, f in ipairs(list or {}) do
      local kids = f:getChildren() or {}
      local ph = f:getPhotos(false) or {}
      local n = #ph
      if n >= 80 then
        local t = 0
        local okT, v = LrTasks.pcall(function() return ph[math.floor(n / 2)]:getRawMetadata('dateTimeOriginal') end)
        if okT and type(v) == 'number' then t = v end
        out[#out + 1] = { folder = f, name = f:getName(), path = f:getPath(), n = n, t = t }
      end
      if depth < 6 and #kids > 0 then walk(kids, depth + 1) end
    end
  end
  walk(catalog:getFolders(), 0)
  table.sort(out, function(a, b) if a.t ~= b.t then return a.t > b.t end return a.path:lower() > b.path:lower() end)   -- najnowsze sesje na górze
  return out
end

function K.run()
  LrFunctionContext.callWithContext('LenslieKreator', function(context)
    local ok, why = W.ready()
    if not ok then LrDialogs.message('Lenslie Styl', why, 'critical') return end
    if not require('Licencja').ok() then return end
    local catalog = LrApplication.activeCatalog()
    local scan = LrProgressScope { title = W.t('Lenslie Styl – szukam sesji w katalogu', 'Lenslie Styl – finding weddings in your catalog'), functionContext = context }
    local list = folders(catalog)
    scan:done()
    if #list == 0 then
      LrDialogs.message('Lenslie Styl', W.t('Nie znalazłem w katalogu folderów z co najmniej 80 zdjęciami. Zaimportuj gotową sesję i spróbuj ponownie.', 'No folders with at least 80 photos were found in your catalog. Import a finished wedding and try again.'), 'info')
      return
    end
    local f = LrView.osFactory()
    local props = LrBinding.makePropertyTable(context)
    local rows = {}
    for i, it in ipairs(list) do
      if i > 150 then break end
      props['c' .. i] = false
      local LrDate = import 'LrDate'
      local parent = it.t > 0 and LrDate.timeToUserFormat(it.t, '%d.%m.%Y') or (it.path:match('([^/\\]+)[/\\][^/\\]+$') or '')
      rows[#rows + 1] = f:row {
        f:checkbox { value = LrView.bind('c' .. i), title = it.name, width_in_chars = 34 },
        f:static_text { title = W.zdjec(it.n), width_in_chars = 9, font = '<system/small>' },
        f:static_text { title = parent, font = '<system/small>', width_in_chars = 18 },
      }
    end
    local view = f:column {
      bind_to_object = props, spacing = f:control_spacing(),
      f:row {
        spacing = f:label_spacing(),
        f:picture { value = _PLUGIN:resourceId('logo.png') },
        f:column {
          f:static_text { title = W.t('Naucz program swojego stylu', 'Teach Lenslie Styl your style'), font = '<system/bold>' },
          f:static_text { title = W.t('Zaznacz 2–3 wesela, które masz już obrobione tak, jak lubisz. Najlepiej najnowsze.', 'Check 2–3 weddings you\'ve already edited the way you like. Recent ones work best.'), width_in_chars = 62 },
        },
      },
      f:scrolled_view { width = 560, height = 300, horizontal_scroller = false, f:column(rows) },
      f:static_text { title = W.t('Program uczy się w tle (ok. 0,5 s na zdjęcie) – możesz w tym czasie pracować. Zdjęcia nieobrobione pomija.', 'It learns in the background (about 0.5 s per photo) – you can keep working. Unedited photos are skipped.'), font = '<system/small>', width_in_chars = 70, height_in_lines = 2 },
    }
    local r = LrDialogs.presentModalDialog { title = W.t('Lenslie Styl – pierwsza nauka', 'Lenslie Styl – first learning'), contents = view, actionVerb = W.t('Ucz się', 'Learn'), cancelVerb = W.t('Później', 'Later') }
    local prefs = LrPrefs.prefsForPlugin()
    prefs.kreatorAt = os.time()
    if r ~= 'ok' then return end
    local chosen = {}
    for i = 1, math.min(#list, 150) do if props['c' .. i] then chosen[#chosen + 1] = list[i] end end
    if #chosen == 0 then LrDialogs.message('Lenslie Styl', W.t('Nie zaznaczyłeś żadnego wesela.', 'No wedding selected.'), 'info') return end
    local total = 0
    for _, it in ipairs(chosen) do total = total + it.n end
    pcall(LrDialogs.showBezel, W.t('Lenslie Styl: uczę się na ', 'Lenslie Styl: learning from ') .. W.zdjec(total) .. ', ' .. W.czas(total), 4)
    total = 0
    for k, it in ipairs(chosen) do
      local photos = it.folder:getPhotos(false)
      pcall(LrDialogs.showBezel, W.t('Lenslie Styl uczy się: ', 'Lenslie Styl is learning: ') .. it.name .. ' (' .. k .. W.t(' z ', ' of ') .. #chosen .. ')', 3)
      W.learnPhotos(photos, it.name, false)
      total = total + #photos
    end
    prefs.kreatorDone = true
    local _, txt = W.run('ocena')
    local sesje, prog, preset = txt:match('OCENA|(%d+)|(%d+)|(%d+)')
    local _, stats = W.run('stats')
    local msg = (stats or ''):gsub('%s+$', '') .. '\n\n'
    if sesje and tonumber(sesje) >= 2 and tonumber(prog) > 0 then
      msg = msg .. W.t('Sprawdziłem się uczciwie: na weselu, którego nie widziałem, prawie bez poprawek trafiłbym ', 'Honest check: on a wedding it hadn\'t seen, it would have gotten ') .. prog .. W.t('% zdjęć (sam preset: ', '% of photos nearly right (preset alone: ') .. preset .. '%).\n\n'
    else
      msg = msg .. W.t('Dodaj jeszcze jedno wesele – wtedy pokażę, ile trafiam.\n\n', 'Add one more wedding and it will show you its hit rate.\n\n')
    end
    msg = msg .. W.t('Teraz: zaznacz zdjęcia nowej sesji → Library → Plug-in Extras → „Lenslie Styl: Match Selected Photos…”. Z każdym wyeksportowanym weselem program będzie trafiał lepiej.', 'Next: select the photos of a new wedding, then choose Library → Plug-in Extras → “Lenslie Styl: Match Selected Photos…”. Every exported wedding makes it better.')
    LrDialogs.message(W.t('Lenslie Styl – nauczony', 'Lenslie Styl – trained'), msg, 'info')
  end)
end

-- czy pokazać kreator automatycznie (nowy użytkownik: program jeszcze nic nie umie)
function K.needed()
  local prefs = LrPrefs.prefsForPlugin()
  if prefs.kreatorDone then return false end
  local LrFileUtils = import 'LrFileUtils'
  local LrPathUtils = import 'LrPathUtils'
  if LrFileUtils.exists(LrPathUtils.child(W.app, 'dane.npz')) then prefs.kreatorDone = true return false end
  return true
end

return K
