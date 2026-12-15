local LrPathUtils = import 'LrPathUtils'
local LrFileUtils = import 'LrFileUtils'
local LrTasks = import 'LrTasks'

local W = {}
W.home = LrPathUtils.getStandardFilePath('home')
-- folder programu = folder, w którym leży ta wtyczka (można go przenieść w dowolne miejsce)
W.app = LrPathUtils.parent(_PLUGIN.path)
W.win = WIN_ENV and true or false
W.uv = W.win and LrPathUtils.child(LrPathUtils.child(LrPathUtils.child(W.home, '.local'), 'bin'), 'uv.exe') or LrPathUtils.child(W.home, '.local/bin/uv')
W.tmp = LrPathUtils.child(W.app, 'tmp')

-- uv (uruchamia program w Pythonie): instaluje się sam przy pierwszym użyciu, bez Terminala
function W.ensureUv()
  if LrFileUtils.exists(W.uv) then return true end
  local LrProgressScope = import 'LrProgressScope'
  local p = LrProgressScope { title = 'Lenslie Styl – instaluję (jednorazowo)' }
  p:setCaption('Pobieram składniki programu… (ok. minuty)')
  LrTasks.pcall(function() p:setIndeterminate() end)
  if W.win then
    LrTasks.execute('powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"')
  else
    LrTasks.execute('/bin/bash -c "curl -LsSf https://astral.sh/uv/install.sh | sh" >> "' .. LrPathUtils.child(W.app, 'log.txt') .. '" 2>&1')
  end
  p:done()
  return LrFileUtils.exists(W.uv)
end

function W.ready()
  if not LrFileUtils.exists(LrPathUtils.child(W.app, 'styl.py')) then return false, 'Wtyczka musi leżeć w folderze „Lenslie Styl” obok pliku styl.py.' end
  if not W.ensureUv() then return false, 'Nie udało się zainstalować składników programu. Sprawdź połączenie z internetem i spróbuj ponownie.' end
  LrFileUtils.createAllDirectories(W.tmp)
  return true
end

-- uruchamia styl.py; zwraca (ok, tekst z wyjścia)
function W.run(args)
  LrFileUtils.createAllDirectories(W.tmp)
  local out = LrPathUtils.child(W.tmp, 'wynik-' .. tostring(math.random(100000, 999999)) .. '.txt')
  local cmd = '"' .. W.uv .. '" run --quiet --script "' .. LrPathUtils.child(W.app, 'styl.py') .. '" ' .. args .. ' > "' .. out .. '" 2>&1'
  if W.win then cmd = '"' .. cmd .. '"' end   -- Windows (cmd.exe): całe polecenie w dodatkowym cudzysłowie
  local code = LrTasks.execute(cmd)
  local txt = LrFileUtils.readFile(out) or ''
  LrFileUtils.delete(out)
  return code == 0, txt
end

function W.q(s) return '"' .. s .. '"' end

-- wersja wtyczki (z Info.lua)
function W.version()
  local t = LrFileUtils.readFile(LrPathUtils.child(_PLUGIN.path, 'Info.lua')) or ''
  local a, b, c = t:match('major%s*=%s*(%d+).-minor%s*=%s*(%d+).-revision%s*=%s*(%d+)')
  return a and (a .. '.' .. b .. '.' .. c) or ''
end

-- automatyczna aktualizacja z GitHuba (raz na uruchomienie Lightrooma albo na żądanie); true = trzeba zrestartować Lightrooma
local checked = false
function W.update(force)
  if checked and not force then return false end
  checked = true
  local _, txt = W.run('update')
  local ver, plug, notes = txt:match('AKTUALIZACJA|([^|]*)|([01])|([^\n]*)')
  local LrDialogs = import 'LrDialogs'
  if not ver then
    if force then LrDialogs.message('Lenslie Styl', 'Masz najnowszą wersję.', 'info') end
    return false
  end
  if plug == '1' then
    LrDialogs.message('Lenslie Styl zaktualizowane do wersji ' .. ver, notes .. '\n\nNowa wersja wtyczki jest już pobrana. Zamknij i uruchom ponownie Lightrooma.', 'info')
    return true
  end
  LrDialogs.message('Lenslie Styl zaktualizowane do wersji ' .. ver, notes, 'info')
  return false
end

-- tylko pliki RAW (podglądy robione są z RAW-ów)
function W.raws(photos)
  local r = {}
  for _, p in ipairs(photos) do
    if p:getRawMetadata('fileFormat') == 'RAW' then  -- kopie wirtualne też (wygodne do testów)
      local path = p:getRawMetadata('path')
      if path and LrFileUtils.exists(path) then r[#r + 1] = { photo = p, path = path } end
    end
  end
  return r
end

-- nazwa sesji z folderu („Basia i Kuba po selekcji”, a dla „po selekcji” – folder wyżej)
function W.sessionName(path)
  local s = LrPathUtils.leafName(LrPathUtils.parent(path))
  local low = s:lower()
  if low == 'po selekcji' or low == 'do selekcji' or #s < 4 then
    s = LrPathUtils.leafName(LrPathUtils.parent(LrPathUtils.parent(path)))
  end
  return s
end

-- zdjęcia z otwartego folderu albo kolekcji (żeby „ucz się” nie wymagało zaznaczania)
function W.activePhotos(catalog)
  local photos, seen = {}, {}
  for _, src in ipairs(catalog:getActiveSources() or {}) do
    if type(src) ~= 'string' then
      local ok, list = LrTasks.pcall(function() return src:getPhotos(true) end)
      if not ok then ok, list = LrTasks.pcall(function() return src:getPhotos() end) end
      for _, p in ipairs((ok and list) or {}) do
        if not seen[p.localIdentifier] then seen[p.localIdentifier] = true; photos[#photos + 1] = p end
      end
    end
  end
  if #photos == 0 then photos = catalog:getTargetPhotos() end
  return photos
end

-- pozostałe suwaki (zapisywane do nauki, ta sama kolejność co EXTRA w styl.py)
W.EXTRA = { 'Tint', 'Highlights2012', 'Shadows2012', 'Whites2012', 'Blacks2012', 'Contrast2012', 'Vibrance', 'Saturation',
  'HueAdjustmentOrange', 'SaturationAdjustmentOrange', 'LuminanceAdjustmentOrange',
  'HueAdjustmentYellow', 'SaturationAdjustmentYellow', 'LuminanceAdjustmentYellow',
  'HueAdjustmentGreen', 'SaturationAdjustmentGreen', 'LuminanceAdjustmentGreen',
  'HueAdjustmentAqua', 'SaturationAdjustmentAqua', 'LuminanceAdjustmentAqua',
  'HueAdjustmentBlue', 'SaturationAdjustmentBlue', 'LuminanceAdjustmentBlue' }

-- zapis ustawień zdjęć do nauki (ścieżka, sesja, ekspozycja, temperatura); zwraca liczbę wierszy i listę zdjęć
function W.writeLearn(photos, file)
  local f = io.open(file, 'w'); local n = 0; local used = {}
  for _, p in ipairs(photos) do
    if p:getRawMetadata('fileFormat') == 'RAW' then
      local path = p:getRawMetadata('path')
      local s = p:getDevelopSettings()
      -- pomijamy zdjęcia nieobrobione (zerowa ekspozycja i balans bieli „jak na ujęciu”) – nie ma się z czego uczyć
      local untouched = (s.Exposure2012 == 0) and (s.WhiteBalance == nil or s.WhiteBalance == 'As Shot')
      if path and s.Exposure2012 and s.Temperature and not untouched then
        f:write(path, '\t', LrPathUtils.parent(path), '\t', tostring(s.Exposure2012), '\t', tostring(s.Temperature))
        for _, k in ipairs(W.EXTRA) do f:write('\t', s[k] ~= nil and tostring(s[k]) or '') end
        f:write('\n'); n = n + 1
        used[#used + 1] = p
      end
    end
  end
  f:close(); return n, used
end

-- pole „Lenslie Styl” w panelu Metadane (Biblioteka): stan zdjęcia
function W.mark(catalog, list)
  if #list == 0 then return end
  LrTasks.pcall(function()
    catalog:withPrivateWriteAccessDo(function()
      for _, it in ipairs(list) do
        it.photo:setPropertyForPlugin(_PLUGIN, 'stan', it.stan)
        if it.zmiana then it.photo:setPropertyForPlugin(_PLUGIN, 'zmiana', it.zmiana) end
      end
    end, { timeout = 60 })
  end)
end

function W.zdjec(n)
  local d, s = n % 10, n % 100
  if n == 1 then return '1 zdjęcie' end
  if d >= 2 and d <= 4 and (s < 12 or s > 14) then return n .. ' zdjęcia' end
  return n .. ' zdjęć'
end

local function today() return os.date('%d.%m.%Y') end

-- nauka w tle, widoczna na pasku aktywności Lightrooma; na koniec komunikat i (gdy show) podsumowanie
function W.learnPhotos(photos, label, show)
  local LrProgressScope = import 'LrProgressScope'
  local LrDialogs = import 'LrDialogs'
  local LrApplication = import 'LrApplication'
  local ok, why = W.ready()
  if not ok then if show then LrDialogs.message('Lenslie Styl', why, 'critical') end return end
  local file = LrPathUtils.child(W.tmp, 'nauka-' .. os.time() .. '-' .. math.random(1000, 9999) .. '.tsv')
  local n, used = W.writeLearn(photos, file)
  W.writeExif(used)
  if n == 0 then
    if show then LrDialogs.message('Lenslie Styl', 'Brak obrobionych zdjęć RAW do nauki w tym folderze.', 'info') end
    return
  end
  local p = LrProgressScope { title = 'Lenslie Styl – uczy się: ' .. label }
  local first = not LrFileUtils.exists(LrPathUtils.child(W.app, 'dino.onnx'))
  p:setCaption('Uczę się na ' .. W.zdjec(n) .. ', ' .. W.czas(n) .. (first and ' (pierwszy raz pobieram też mózg AI, 88 MB)' or '') .. ' – możesz dalej pracować')
  LrTasks.pcall(function() p:setIndeterminate() end)
  local okRun, txt = W.run('learn ' .. W.q(file))
  p:done()
  LrFileUtils.delete(file)
  if not okRun then
    if show then LrDialogs.message('Lenslie Styl – błąd nauki', txt, 'critical') end
    return
  end
  local list = {}
  for _, ph in ipairs(used) do list[#list + 1] = { photo = ph, stan = 'Nauczone ' .. today() } end
  W.mark(LrApplication.activeCatalog(), list)
  W.forgetPending(used)
  local trafne = txt:match('prawie trafione[^:]*:%s*(%d+)%%')
  LrTasks.pcall(LrDialogs.showBezel, 'Lenslie Styl nauczył się: ' .. W.zdjec(n) .. (trafne and (' · trafione na tej sesji: ' .. trafne .. '%') or ''), 5)
  if show then W.summary('Nauka zakończona', label, txt) end
end

-- Windows: dane EXIF z Lightrooma dla programu (podgląd wyciągnięty z RAW-a ich nie ma)
function W.writeExif(photos)
  if not W.win then return end
  local LrDate = import 'LrDate'
  LrFileUtils.createAllDirectories(W.tmp)
  local ef = LrPathUtils.child(W.tmp, 'exif.tsv')
  local at = LrFileUtils.exists(ef) and LrFileUtils.fileAttributes and LrFileUtils.fileAttributes(ef)
  if at and (at.fileSize or 0) > 5000000 then LrFileUtils.delete(ef) end
  local f = io.open(ef, 'a')
  if not f then return end
  for _, p in ipairs(photos) do
    local ok = LrTasks.pcall(function()
      local raw = function(k) local o, v = LrTasks.pcall(function() return p:getRawMetadata(k) end) return o and v or nil end
      local fmt = function(k) local o, v = LrTasks.pcall(function() return p:getFormattedMetadata(k) end) return o and v or nil end
      local path = raw('path')
      if not path then return end
      local t = raw('dateTimeOriginal')
      local fl = fmt('flash') or ''
      local fired = (fl:lower():find('did fire') or fl:lower():find('wyzw') or fl:lower():find('błys')) and '1' or (fl ~= '' and '0' or '')
      f:write(path, '\t', tostring(raw('isoSpeedRating') or ''), '\t', tostring(raw('shutterSpeed') or ''), '\t', tostring(raw('aperture') or ''), '\t',
        fired, '\t', (type(t) == 'number' and LrDate.timeToUserFormat(t, '%Y:%m:%d %H:%M:%S') or ''), '\t', tostring(fmt('cameraModel') or ''), '\t',
        tostring(raw('exposureBias') or ''), '\n')
    end)
  end
  f:close()
end

-- szacowany czas (ok. 0,5 s na zdjęcie)
function W.czas(n)
  local m = math.ceil(n * 0.5 / 60)
  if m <= 1 then return 'ok. minuty' end
  return 'ok. ' .. m .. ' min'
end

-- „Wyślij dziennik”: plik na Biurku + gotowy e-mail do pomocy (bez zdjęć – tylko zapis działania programu)
function W.sendLog()
  local LrApplication = import 'LrApplication'
  local LrShell = import 'LrShell'
  local LrHttp = import 'LrHttp'
  local LrDialogs = import 'LrDialogs'
  local okS, stats = W.run('stats')
  local log = LrFileUtils.readFile(LrPathUtils.child(W.app, 'log.txt')) or '(brak dziennika)'
  if #log > 60000 then log = log:sub(-60000) end
  local desk = LrPathUtils.getStandardFilePath('desktop')
  local file = LrPathUtils.child(desk, 'Lenslie Styl – dziennik.txt')
  local f = io.open(file, 'w')
  if not f then LrDialogs.message('Lenslie Styl', 'Nie mogę zapisać pliku na Biurku.', 'critical') return end
  f:write('Lenslie Styl ', W.version(), '\n', 'Lightroom ', tostring(LrApplication.versionString and LrApplication.versionString() or ''), '\n',
    'System: ', (WIN_ENV and 'Windows' or 'macOS'), '\n', 'Program: ', ((stats or ''):gsub('%s+$', '')), '\n\n', log)
  f:close()
  LrShell.revealInShell(file)
  LrHttp.openUrlInBrowser('mailto:mediawojtczak@gmail.com?subject=' .. 'Lenslie%20Styl%20-%20problem' ..
    '&body=' .. 'Opisz%20kr%C3%B3tko%2C%20co%20si%C4%99%20sta%C5%82o%2C%20i%20do%C5%82%C4%85cz%20plik%20%E2%80%9ELenslie%20Styl%20%E2%80%93%20dziennik.txt%E2%80%9D%20z%20Biurka.')
  LrDialogs.message('Lenslie Styl', 'Plik „Lenslie Styl – dziennik.txt” jest na Biurku (bez zdjęć, tylko zapis działania programu).\n\nOtworzył się e-mail do pomocy – dołącz ten plik i wyślij.', 'info')
end

-- ładne podsumowanie (tekst z programu podzielony na linie)
function W.summary(title, label, txt)
  local LrView = import 'LrView'
  local LrDialogs = import 'LrDialogs'
  local f = LrView.osFactory()
  local rows = {}
  for line in (txt or ''):gmatch('[^\n]+') do
    line = line:gsub('^%s*•%s*', '•  ')
    if line:match('^TRAFNO') or line:match('^Poprzednie') then
      rows[#rows + 1] = f:static_text { title = line, font = '<system/bold>', width_in_chars = 56 }
    else
      rows[#rows + 1] = f:static_text { title = line, width_in_chars = 56, height_in_lines = (#line > 60) and 2 or 1 }
    end
  end
  local head = f:row {
    spacing = f:label_spacing(),
    f:picture { value = _PLUGIN:resourceId('logo.png') },
    f:column { f:static_text { title = title, font = '<system/bold>' }, f:static_text { title = label } },
  }
  LrDialogs.presentModalDialog { title = 'Lenslie Styl', contents = f:column { spacing = f:control_spacing(), head, f:separator { fill_horizontal = 1 }, f:column(rows) }, cancelVerb = '< exclude >', actionVerb = 'OK' }
end

-- sesje dopasowane programem: zapamiętane, żeby przypomnieć o nauce i uczyć się przy następnym dopasowaniu
function W.remember(items, label)
  local prefs = (import 'LrPrefs').prefsForPlugin()
  local ids = prefs.pending or {}
  for _, it in ipairs(items) do ids[#ids + 1] = it.photo.localIdentifier end
  prefs.pending = ids
  local s = prefs.pendingSessions or {}
  s[label] = os.time()
  prefs.pendingSessions = s
end

function W.forgetPending(photos)
  local prefs = (import 'LrPrefs').prefsForPlugin()
  local drop = {}
  for _, p in ipairs(photos) do drop[p.localIdentifier] = true end
  local keep = {}
  for _, id in ipairs(prefs.pending or {}) do if not drop[id] then keep[#keep + 1] = id end end
  prefs.pending = keep
  if #keep == 0 then prefs.pendingSessions = {} end
end

-- nauka na poprzednio dopasowanych sesjach (gdy zaczynasz następną) – w tle, z paskiem aktywności
function W.learnPending(catalog, items)
  local prefs = (import 'LrPrefs').prefsForPlugin()
  local ids = prefs.pending or {}
  if #ids == 0 then return 0 end
  local now = {}
  for _, it in ipairs(items or {}) do now[it.photo.localIdentifier] = true end
  local photos = {}
  for _, id in ipairs(ids) do
    if not now[id] then local p = catalog:getPhotoByLocalId(id); if p then photos[#photos + 1] = p end end
  end
  if #photos == 0 then return 0 end
  LrTasks.startAsyncTask(function() W.learnPhotos(photos, 'poprzednia sesja', false) end)
  return #photos
end

-- przy imporcie starej wersji: nauka w tle bez okna (akcja po eksporcie)
function W.learnInBackground(photos, label)
  LrTasks.startAsyncTask(function() W.learnPhotos(photos, label or 'eksport', false) end)
end

return W
