local LrPathUtils = import 'LrPathUtils'
local LrFileUtils = import 'LrFileUtils'
local LrTasks = import 'LrTasks'

local W = {}
W.home = LrPathUtils.getStandardFilePath('home')
-- folder programu = folder, w którym leży ta wtyczka (można go przenieść w dowolne miejsce)
W.app = LrPathUtils.parent(_PLUGIN.path)
W.uv = LrPathUtils.child(W.home, '.local/bin/uv')
W.tmp = LrPathUtils.child(W.app, 'tmp')

function W.ready()
  if not LrFileUtils.exists(W.uv) then return false, 'Brak programu „uv”. Zainstaluj go poleceniem z instrukcji (krok 1).' end
  if not LrFileUtils.exists(LrPathUtils.child(W.app, 'styl.py')) then return false, 'Wtyczka musi leżeć w folderze „Lenslie Styl” obok pliku styl.py.' end
  LrFileUtils.createAllDirectories(W.tmp)
  return true
end

-- uruchamia styl.py; zwraca (ok, tekst z wyjścia)
function W.run(args)
  local out = LrPathUtils.child(W.tmp, 'wynik.txt')
  local cmd = '"' .. W.uv .. '" run --quiet --script "' .. LrPathUtils.child(W.app, 'styl.py') .. '" ' .. args .. ' > "' .. out .. '" 2>&1'
  local code = LrTasks.execute(cmd)
  local txt = LrFileUtils.readFile(out) or ''
  return code == 0, txt
end

function W.q(s) return '"' .. s .. '"' end

-- automatyczna aktualizacja z GitHuba (raz na uruchomienie Lightrooma); zwraca true, gdy trzeba zrestartować Lightrooma
local checked = false
function W.update()
  if checked then return false end
  checked = true
  local _, txt = W.run('update')
  local ver, plug, notes = txt:match('AKTUALIZACJA|([^|]*)|([01])|([^\n]*)')
  if not ver then return false end
  local LrDialogs = import 'LrDialogs'
  if plug == '1' then
    LrDialogs.message('Lenslie Styl zaktualizowane do wersji ' .. ver, notes .. '\n\nNowa wersja wtyczki jest już pobrana. Zamknij i uruchom ponownie Lightrooma, a potem kliknij jeszcze raz.', 'info')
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

-- zapis ustawień zdjęć do nauki (ścieżka, sesja, ekspozycja, temperatura); zwraca liczbę wierszy
function W.writeLearn(photos, file)
  local f = io.open(file, 'w'); local n = 0
  for _, p in ipairs(photos) do
    if p:getRawMetadata('fileFormat') == 'RAW' then
      local path = p:getRawMetadata('path')
      local s = p:getDevelopSettings()
      -- pomijamy zdjęcia nieobrobione (zerowa ekspozycja i balans bieli „jak na ujęciu”) – nie ma się z czego uczyć
      local untouched = (s.Exposure2012 == 0) and (s.WhiteBalance == nil or s.WhiteBalance == 'As Shot')
      if path and s.Exposure2012 and s.Temperature and not untouched then
        f:write(path, '\t', LrPathUtils.parent(path), '\t', tostring(s.Exposure2012), '\t', tostring(s.Temperature), '\n'); n = n + 1
      end
    end
  end
  f:close(); return n
end

-- nauka w tle (nie blokuje Lightrooma)
function W.learnInBackground(file)
  local cmd = '"' .. W.uv .. '" run --quiet --script "' .. LrPathUtils.child(W.app, 'styl.py') .. '" learn "' .. file .. '" >> "' .. LrPathUtils.child(W.app, 'log.txt') .. '" 2>&1 &'
  LrTasks.execute(cmd)
end

-- sesje dopasowane programem: przy następnym dopasowaniu nauka na ich końcowych ustawieniach
function W.remember(items)
  local prefs = (import 'LrPrefs').prefsForPlugin()
  local ids = prefs.pending or {}
  for _, it in ipairs(items) do ids[#ids + 1] = it.photo.localIdentifier end
  prefs.pending = ids
end

function W.learnPending(catalog, items)
  local prefs = (import 'LrPrefs').prefsForPlugin()
  local ids = prefs.pending or {}
  if #ids == 0 then return 0 end
  local now = {}
  for _, it in ipairs(items or {}) do now[it.photo.localIdentifier] = true end
  local photos, keep = {}, {}
  for _, id in ipairs(ids) do
    if now[id] then keep[#keep + 1] = id   -- ta sama sesja dopasowywana ponownie – jeszcze nie skończona
    else local p = catalog:getPhotoByLocalId(id); if p then photos[#photos + 1] = p end end
  end
  local file = LrPathUtils.child(W.tmp, 'nauka-auto-' .. os.time() .. '.tsv')
  local n = W.writeLearn(photos, file)
  prefs.pending = keep
  if n > 0 then W.learnInBackground(file) end
  return n
end

return W
