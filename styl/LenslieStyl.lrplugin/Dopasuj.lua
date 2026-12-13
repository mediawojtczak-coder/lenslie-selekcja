local LrTasks = import 'LrTasks'
local LrApplication = import 'LrApplication'
local LrDialogs = import 'LrDialogs'
local LrProgressScope = import 'LrProgressScope'
local LrPathUtils = import 'LrPathUtils'
local LrFunctionContext = import 'LrFunctionContext'
local LrBinding = import 'LrBinding'
local LrView = import 'LrView'
local LrPrefs = import 'LrPrefs'
local W = require 'Wspolne'

local KOLEKCJA = 'Lenslie Styl – do sprawdzenia'

local function fmt(x, d) return string.format('%.' .. (d or 1) .. 'f', x):gsub('%.', ',') end

LrTasks.startAsyncTask(function()
  LrFunctionContext.callWithContext('LenslieStyl', function(context)
    local ok, why = W.ready()
    if not ok then LrDialogs.message('Lenslie Styl', why, 'critical') return end
    if W.update() then return end   -- nowa wersja wtyczki pobrana: najpierw restart Lightrooma
    local catalog = LrApplication.activeCatalog()
    local items = W.raws(catalog:getTargetPhotos())
    if #items == 0 then LrDialogs.message('Lenslie Styl', 'Zaznacz zdjęcia RAW (pliki muszą być na podłączonym dysku).', 'info') return end

    -- automatyczna nauka na poprzednio dopasowanych sesjach (z Twoimi poprawkami)
    local learned = W.learnPending(catalog, items)
    local _, stats = W.run('stats')
    if learned > 0 then stats = stats:gsub('%s+$', '') .. ' Uczę się w tle na ' .. learned .. ' zdjęciach z poprzedniej sesji.' end
    local sesja = LrPathUtils.leafName(LrPathUtils.parent(items[1].path))
    if sesja == 'po selekcji' or sesja == 'PO SELEKCJI' or #sesja < 4 then
      sesja = LrPathUtils.leafName(LrPathUtils.parent(LrPathUtils.parent(items[1].path))) .. ' / ' .. sesja
    end

    -- lista Twoich presetów
    local prefs = LrPrefs.prefsForPlugin()
    local presetItems = { { title = '— bez presetu (już nałożony) —', value = '' } }
    local skinItems = { { title = '— bez wygładzania —', value = '' } }
    local teethItems = { { title = '— bez wybielania —', value = '' } }
    local bgItems = { { title = '— bez zmian tła —', value = '' } }
    for _, folder in ipairs(LrApplication.developPresetFolders()) do
      local fname = folder:getName()
      for _, pr in ipairs(folder:getDevelopPresets()) do
        presetItems[#presetItems + 1] = { title = fname .. ' / ' .. pr:getName(), value = pr:getUuid() }
        -- presety adaptacyjne Lightrooma (same wykrywają osoby i skórę)
        local low = (fname .. ' ' .. pr:getName()):lower()
        if fname:find('Adapt') or low:find('tło') or low:find('tla') or low:find('tło') or low:find('background') or low:find('subject') or low:find('obiekt') or low:find('niebo') or low:find('sky') then
          bgItems[#bgItems + 1] = { title = fname .. ' / ' .. pr:getName(), value = pr:getUuid() }
        end
        if fname:find('Adapt') or fname:find('Portr') then
          skinItems[#skinItems + 1] = { title = fname .. ' / ' .. pr:getName(), value = pr:getUuid() }
          teethItems[#teethItems + 1] = { title = fname .. ' / ' .. pr:getName(), value = pr:getUuid() }
        end
      end
    end

    -- okno z ustawieniami
    local props = LrBinding.makePropertyTable(context)
    props.preset = prefs.preset or ''
    props.skin = prefs.skin
    if props.skin == nil then  -- pierwszy raz: od razu wybierz wygładzanie skóry z presetów adaptacyjnych
      props.skin = ''
      for _, it in ipairs(skinItems) do
        local t = it.title:lower()
        if t:find('skór') or t:find('skin') or t:find('wygładz') or t:find('smooth') then props.skin = it.value break end
      end
    end
    props.teeth = prefs.teeth
    if props.teeth == nil then  -- pierwszy raz: od razu wybierz wybielanie zębów
      props.teeth = ''
      for _, it in ipairs(teethItems) do
        local t = it.title:lower()
        if t:find('zęb') or t:find('zeb') or t:find('teeth') or t:find('wybiel') or t:find('whiten') then props.teeth = it.value break end
      end
    end
    props.bg = prefs.bg
    if props.bg == nil then  -- pierwszy raz: preset z „tło”/„background” w nazwie (np. Twój „Lenslie – tło”)
      props.bg = ''
      for _, it in ipairs(bgItems) do
        local t = it.title:lower()
        if t:find('tło') or t:find('background') then props.bg = it.value break end
      end
    end
    props.upright = prefs.upright ~= false
    props.exp = true
    props.wb = true
    props.sila = 75
    props.flag = true
    local f = LrView.osFactory()
    local bind = LrView.bind
    local view = f:column {
      bind_to_object = props, spacing = f:control_spacing(),
      f:static_text { title = 'Sesja: ' .. sesja .. ' · ' .. #items .. ' zdjęć', font = '<system/bold>' },
      f:static_text { title = (stats:gsub('%s+$', '')) .. ' Wybierz preset – program nałoży go i dopasuje każde zdjęcie.', width_in_chars = 50, height_in_lines = 2 },
      f:separator { fill_horizontal = 1 },
      f:row { f:static_text { title = 'Preset:' }, f:popup_menu { items = presetItems, value = bind 'preset', width_in_chars = 40 } },
      f:row { f:static_text { title = 'Wygładzanie skóry:' }, f:popup_menu { items = skinItems, value = bind 'skin', width_in_chars = 36 } },
      f:row { f:static_text { title = 'Wybielanie zębów:' }, f:popup_menu { items = teethItems, value = bind 'teeth', width_in_chars = 36 } },
      f:row { f:static_text { title = 'Tło (maska AI):' }, f:popup_menu { items = bgItems, value = bind 'bg', width_in_chars = 36 } },
      f:static_text { title = 'Lightroom sam znajdzie twarze, skórę i zęby (presety adaptacyjne). Przy wielu zdjęciach to potrwa dłużej.', width_in_chars = 50, height_in_lines = 2 },
      f:checkbox { title = 'Prostowanie kadru (wyrównanie horyzontu – Lightroom Upright: Poziom)', value = bind 'upright' },
      f:separator { fill_horizontal = 1 },
      f:static_text { title = 'Co dopasować do każdego zdjęcia:' },
      f:row { f:checkbox { title = 'Ekspozycja', value = bind 'exp' }, f:checkbox { title = 'Balans bieli (temperatura)', value = bind 'wb' } },
      f:row {
        f:static_text { title = 'Siła dopasowania:' },
        f:slider { value = bind 'sila', min = 0, max = 100, integral = true, width_in_chars = 22 },
        f:static_text { title = bind { key = 'sila', transform = function(v) return string.format('%d%%', v) end }, width_in_chars = 5 },
      },
      f:checkbox { title = 'Zdjęcia z dużą zmianą dodaj do kolekcji „' .. KOLEKCJA .. '”', value = bind 'flag' },
      f:static_text { title = 'Wszystko da się cofnąć: Edycja → Cofnij.' },
    }
    local res = LrDialogs.presentModalDialog { title = 'Lenslie Styl', contents = view, actionVerb = 'Dopasuj ' .. #items .. ' zdjęć', cancelVerb = 'Anuluj' }
    if res ~= 'ok' then return end
    prefs.preset = props.preset
    prefs.skin = props.skin
    prefs.teeth = props.teeth
    prefs.bg = props.bg
    prefs.upright = props.upright
    local sila = props.sila / 100

    local progress = LrProgressScope { title = 'Lenslie Styl – nakładam preset i maski', functionContext = context }
    progress:setCaption('Preset, skóra, zęby, tło, prostowanie… (' .. #items .. ' zdjęć)')
    -- 1) nałożenie presetu
    if props.preset ~= '' then
      local preset = LrApplication.developPresetByUuid(props.preset)
      if preset then
        catalog:withWriteAccessDo('Lenslie Styl: preset', function()
          for _, it in ipairs(items) do it.photo:applyDevelopPreset(preset) end
        end, { timeout = 300 })
      end
    end
    progress:setCaption('Wygładzanie skóry…')
    -- 2) wygładzanie skóry (preset adaptacyjny – Lightroom sam wykrywa osoby)
    if props.skin ~= '' then
      local sp = LrApplication.developPresetByUuid(props.skin)
      if sp then
        catalog:withWriteAccessDo('Lenslie Styl: wygładzanie skóry', function()
          for _, it in ipairs(items) do it.photo:applyDevelopPreset(sp) end
        end, { timeout = 300 })
      end
    end
    progress:setCaption('Wybielanie zębów…')
    -- 2b) wybielanie zębów (preset adaptacyjny)
    if props.teeth ~= '' then
      local tp = LrApplication.developPresetByUuid(props.teeth)
      if tp then
        catalog:withWriteAccessDo('Lenslie Styl: wybielanie zębów', function()
          for _, it in ipairs(items) do it.photo:applyDevelopPreset(tp) end
        end, { timeout = 300 })
      end
    end
    progress:setCaption('Maska tła…')
    -- 2c) tło (preset z maską „Wybierz tło” – Lightroom sam oddziela osoby od tła)
    if props.bg ~= '' then
      local bp = LrApplication.developPresetByUuid(props.bg)
      if bp then
        catalog:withWriteAccessDo('Lenslie Styl: tło', function()
          for _, it in ipairs(items) do it.photo:applyDevelopPreset(bp) end
        end, { timeout = 300 })
      end
    end
    progress:setCaption('Prostowanie kadru…')
    -- 3) prostowanie kadru: Upright „Poziom” (tylko horyzont, bez prostowania pionów – ludzie się nie wyciągają)
    if props.upright then
      catalog:withWriteAccessDo('Lenslie Styl: prostowanie', function()
        for _, it in ipairs(items) do it.photo:applyDevelopSettings({ PerspectiveUpright = 3, CropConstrainToWarp = 1 }, 'Lenslie Styl: prostowanie') end
      end, { timeout = 300 })
    end
    if not props.exp and not props.wb then progress:done() LrDialogs.message('Lenslie Styl', 'Gotowe.', 'info') return end
    progress:setCaption('Analizuję zdjęcia…')


    local n = #items
    for i = 1, n, 25 do
      if progress:isCanceled() then return end
      local fp = io.open(LrPathUtils.child(W.tmp, 'partia.tsv'), 'w')
      for j = i, math.min(i + 24, n) do fp:write(items[j].path, '\n') end
      fp:close()
      W.run('prep ' .. W.q(LrPathUtils.child(W.tmp, 'partia.tsv')))
      progress:setPortionComplete(math.min(i + 24, n), n)
      progress:setCaption('Podglądy: ' .. math.min(i + 24, n) .. ' / ' .. n)
    end
    local list = LrPathUtils.child(W.tmp, 'lista.tsv')
    local fl = io.open(list, 'w')
    for _, it in ipairs(items) do fl:write(it.path, '\n') end
    fl:close()
    local outp = LrPathUtils.child(W.tmp, 'poprawki.tsv')
    progress:setCaption('Liczę poprawki…')
    local okRun, txt = W.run('predict ' .. W.q(list) .. ' ' .. W.q(outp))
    if not okRun then LrDialogs.message('Lenslie Styl – błąd', txt, 'critical') return end

    local delta = {}
    for line in io.lines(outp) do
      local p, e, t = line:match('^(.-)\t([-%d%.]+)\t([-%d%.]+)$')
      if p then delta[p] = { e = tonumber(e) * sila, t = tonumber(t) * sila } end
    end

    local done, flagged = 0, {}
    local rec = io.open(LrPathUtils.child(W.app, 'zastosowane.tsv'), 'a')   -- do mierzenia trafności przy nauce
    local emin, emax, tmin, tmax = 0, 0, 0, 0
    catalog:withWriteAccessDo('Lenslie Styl: dopasowanie', function()
      for _, it in ipairs(items) do
        local d = delta[it.path]
        if d then
          local s = it.photo:getDevelopSettings()
          local new = {}
          if props.exp and s.Exposure2012 then new.Exposure2012 = math.max(-5, math.min(5, s.Exposure2012 + d.e)) end
          if props.wb and s.Temperature then
            new.Temperature = math.floor(math.max(2000, math.min(50000, s.Temperature + d.t)) + 0.5)
            new.WhiteBalance = 'Custom'
          end
          it.photo:applyDevelopSettings(new, 'Lenslie Styl')
          if rec and (new.Exposure2012 or s.Exposure2012) and (new.Temperature or s.Temperature) then
            rec:write(it.path, '\t', tostring(new.Exposure2012 or s.Exposure2012), '\t', tostring(new.Temperature or s.Temperature), '\n')
          end
          done = done + 1
          if props.exp then emin = math.min(emin, d.e); emax = math.max(emax, d.e) end
          if props.wb then tmin = math.min(tmin, d.t); tmax = math.max(tmax, d.t) end
          if (props.exp and math.abs(d.e) >= 0.5) or (props.wb and math.abs(d.t) >= 600) then flagged[#flagged + 1] = it.photo end
        end
      end
    end, { timeout = 120 })
    if rec then rec:close() end

    -- zapamiętaj sesję (tylko po udanym dopasowaniu) – przy następnym dopasowaniu program nauczy się na Twoich poprawkach
    W.remember(items)

    local coll
    if props.flag and #flagged > 0 then
      catalog:withWriteAccessDo('Lenslie Styl: kolekcja', function()
        coll = catalog:createCollection(KOLEKCJA, nil, true)
        coll:removeAllPhotos()
        coll:addPhotos(flagged)
      end, { timeout = 60 })
    end
    progress:done()

    local msg = 'Dopasowano ' .. done .. ' z ' .. n .. ' zdjęć.\n\n'
    if props.exp then msg = msg .. 'Ekspozycja: od ' .. fmt(emin) .. ' do +' .. fmt(emax) .. ' EV\n' end
    if props.wb then msg = msg .. 'Temperatura: od ' .. math.floor(tmin) .. ' do +' .. math.floor(tmax) .. ' K\n' end
    if coll then msg = msg .. '\n' .. #flagged .. ' zdjęć z dużą zmianą jest w kolekcji „' .. KOLEKCJA .. '” – warto je sprawdzić.' end
    if props.skin ~= '' or props.teeth ~= '' or props.bg ~= '' then
      msg = msg .. '\n\nWAŻNE – maski AI (skóra, zęby, tło): przejdź do Biblioteki (klawisz G), zaznacz całą sesję (Cmd+A) i wybierz Zdjęcie → Ustawienia programistyczne → Aktualizuj ustawienia SI (skrót Option+Cmd+U). Do tego czasu przy maskach będzie wykrzyknik.'
    end
    msg = msg .. '\n\nPo poprawkach użyj „Lenslie Styl: ucz się z zaznaczonych zdjęć” (albo po prostu wyeksportuj sesję).'
    local r = LrDialogs.confirm('Lenslie Styl – gotowe', msg, coll and 'Pokaż do sprawdzenia' or 'OK', coll and 'Zamknij' or nil)
    if coll and r == 'ok' then catalog:setActiveSources { coll } end
  end)
end)
