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

local KOLEKCJA = W.t('Lenslie Styl – do sprawdzenia', 'Lenslie Styl – to review')

local function fmt(x, d) return string.format('%.' .. (d or 1) .. 'f', x):gsub('%.', ',') end

LrTasks.startAsyncTask(function()
  LrFunctionContext.callWithContext('LenslieStyl', function(context)
    local ok, why = W.ready()
    if not ok then LrDialogs.message('Lenslie Styl', why, 'critical') return end
    if W.update() then return end   -- nowa wersja wtyczki pobrana: najpierw restart Lightrooma
    if not require('Licencja').ok() then return end
    local Kr = require 'Kreator'
    if Kr.needed() then
      if LrDialogs.confirm(W.t('Lenslie Styl – najpierw poznajmy Twój styl', 'Lenslie Styl – let\'s learn your style first'),
          W.t('Program jeszcze nie zna Twojego stylu, więc dopasowałby zdjęcia na ślepo.\n\nWskaż 2–3 gotowe wesela – nauczy się na nich w kilka minut.', 'Lenslie Styl doesn\'t know your style yet, so it would be guessing.\n\nPick 2–3 finished weddings – it will learn from them in a few minutes.'),
          W.t('Wskaż gotowe wesela', 'Pick finished weddings'), W.t('Dopasuj mimo to', 'Match anyway')) == 'ok' then
        Kr.run() return
      end
    end
    local catalog = LrApplication.activeCatalog()
    local items = W.raws(catalog:getTargetPhotos())
    if #items == 0 then LrDialogs.message('Lenslie Styl', W.t('Zaznacz zdjęcia RAW (pliki muszą być na podłączonym dysku).', 'Select RAW photos (the files must be on a connected drive).'), 'info') return end

    -- automatyczna nauka na poprzednio dopasowanych sesjach (z Twoimi poprawkami)
    local learned = W.learnPending(catalog, items)
    local _, stats = W.run('stats')
    if learned > 0 then stats = stats:gsub('%s+$', '') .. W.t(' Uczę się w tle na ', ' Learning in the background from the previous wedding (') .. learned .. W.t(' zdjęciach z poprzedniej sesji.', ' photos).') end
    local sesja = W.sessionName(items[1].path)

    -- lista Twoich presetów
    local prefs = LrPrefs.prefsForPlugin()
    local presetItems = { { title = W.t('— bez presetu (już nałożony) —', '— no preset (already applied) —'), value = '' } }
    local skinItems = { { title = W.t('— bez wygładzania —', '— no skin smoothing —'), value = '' } }
    local teethItems = { { title = W.t('— bez wybielania —', '— no teeth whitening —'), value = '' } }
    local bgItems = { { title = W.t('— bez zmian tła —', '— no background change —'), value = '' } }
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
    local share = LrView.share
    local function lab(t) return f:static_text { title = t, alignment = 'right', width = share 'lab' } end
    local wiedza = (stats:gsub('%s+$', ''))
    local view = f:column {
      bind_to_object = props, spacing = f:control_spacing(), fill_horizontal = 1,
      f:row {
        spacing = f:label_spacing(),
        f:picture { value = _PLUGIN:resourceId('logo.png') },
        f:column {
          f:static_text { title = sesja, font = '<system/bold>', width_in_chars = 44 },
          f:static_text { title = W.zdjec(#items) .. ' RAW · ' .. W.czas(#items) .. ' · ' .. wiedza, width_in_chars = 52, height_in_lines = 2, font = '<system/small>' },
        },
      },
      f:group_box {
        title = W.t('Wygląd (raz dla wszystkich zdjęć)', 'Look (once for all photos)'), fill_horizontal = 1,
        f:row { lab 'Preset:', f:popup_menu { items = presetItems, value = bind 'preset', width_in_chars = 38 } },
        f:row { lab(W.t('Skóra:', 'Skin:')), f:popup_menu { items = skinItems, value = bind 'skin', width_in_chars = 38 } },
        f:row { lab(W.t('Zęby:', 'Teeth:')), f:popup_menu { items = teethItems, value = bind 'teeth', width_in_chars = 38 } },
        f:row { lab(W.t('Tło:', 'Background:')), f:popup_menu { items = bgItems, value = bind 'bg', width_in_chars = 38 } },
        f:row { lab '', f:checkbox { title = W.t('Prostuj horyzont (Upright: Poziom)', 'Straighten horizon (Upright: Level)'), value = bind 'upright' } },
      },
      f:group_box {
        title = W.t('Dopasowanie do każdego zdjęcia (Twój styl)', 'Per-photo match (your style)'), fill_horizontal = 1,
        f:row { lab(W.t('Popraw:', 'Adjust:')), f:checkbox { title = W.t('Ekspozycję', 'Exposure'), value = bind 'exp' }, f:checkbox { title = W.t('Balans bieli', 'White balance'), value = bind 'wb' } },
        f:row {
          lab(W.t('Siła:', 'Strength:')),
          f:slider { value = bind 'sila', min = 0, max = 100, integral = true, width_in_chars = 26 },
          f:static_text { title = bind { key = 'sila', transform = function(v) return string.format('%d%%', v) end }, width_in_chars = 5 },
        },
        f:row { lab '', f:checkbox { title = W.t('Duże zmiany dodaj do kolekcji „do sprawdzenia”', 'Add big changes to the “to review” collection'), value = bind 'flag' } },
      },
      f:static_text { title = W.t('Skórę, zęby i tło Lightroom wykrywa sam. Wszystko cofniesz przez Edit → Undo.', 'Lightroom detects skin, teeth and background automatically. You can undo everything with Edit → Undo.'), font = '<system/small>', width_in_chars = 60 },
    }
    local res = LrDialogs.presentModalDialog { title = 'Lenslie Styl', contents = view, actionVerb = W.t('Dopasuj ', 'Match ') .. W.zdjec(#items), cancelVerb = W.t('Anuluj', 'Cancel') }
    if res ~= 'ok' then return end
    prefs.preset = props.preset
    prefs.skin = props.skin
    prefs.teeth = props.teeth
    prefs.bg = props.bg
    prefs.upright = props.upright
    local sila = props.sila / 100

    local progress = LrProgressScope { title = W.t('Lenslie Styl – dopasowuję ', 'Lenslie Styl – matching ') .. W.zdjec(#items), functionContext = context }
    progress:setCancelable(true)
    progress:setCaption(W.t('Preset, skóra, zęby, tło, prostowanie… (', 'Preset, skin, teeth, background, straightening… (') .. W.zdjec(#items) .. ')')
    -- 1) nałożenie presetu
    if props.preset ~= '' then
      local preset = LrApplication.developPresetByUuid(props.preset)
      if preset then
        catalog:withWriteAccessDo('Lenslie Styl: preset', function()
          for _, it in ipairs(items) do it.photo:applyDevelopPreset(preset) end
        end, { timeout = 300 })
      end
    end
    progress:setCaption(W.t('Wygładzanie skóry…', 'Smoothing skin…'))
    -- 2) wygładzanie skóry (preset adaptacyjny – Lightroom sam wykrywa osoby)
    if props.skin ~= '' then
      local sp = LrApplication.developPresetByUuid(props.skin)
      if sp then
        catalog:withWriteAccessDo('Lenslie Styl: wygładzanie skóry', function()
          for _, it in ipairs(items) do it.photo:applyDevelopPreset(sp) end
        end, { timeout = 300 })
      end
    end
    progress:setCaption(W.t('Wybielanie zębów…', 'Whitening teeth…'))
    -- 2b) wybielanie zębów (preset adaptacyjny)
    if props.teeth ~= '' then
      local tp = LrApplication.developPresetByUuid(props.teeth)
      if tp then
        catalog:withWriteAccessDo('Lenslie Styl: wybielanie zębów', function()
          for _, it in ipairs(items) do it.photo:applyDevelopPreset(tp) end
        end, { timeout = 300 })
      end
    end
    progress:setCaption(W.t('Maska tła…', 'Background mask…'))
    -- 2c) tło (preset z maską „Wybierz tło” – Lightroom sam oddziela osoby od tła)
    if props.bg ~= '' then
      local bp = LrApplication.developPresetByUuid(props.bg)
      if bp then
        catalog:withWriteAccessDo('Lenslie Styl: tło', function()
          for _, it in ipairs(items) do it.photo:applyDevelopPreset(bp) end
        end, { timeout = 300 })
      end
    end
    progress:setCaption(W.t('Prostowanie kadru…', 'Straightening…'))
    -- 3) prostowanie kadru: Upright „Poziom” (tylko horyzont, bez prostowania pionów – ludzie się nie wyciągają)
    if props.upright then
      catalog:withWriteAccessDo('Lenslie Styl: prostowanie', function()
        for _, it in ipairs(items) do it.photo:applyDevelopSettings({ PerspectiveUpright = 3, CropConstrainToWarp = 1 }, 'Lenslie Styl: prostowanie') end
      end, { timeout = 300 })
    end
    if not props.exp and not props.wb then progress:done() LrDialogs.message('Lenslie Styl', W.t('Gotowe.', 'Done.'), 'info') return end
    progress:setCaption(W.t('Analizuję zdjęcia…', 'Analyzing photos…'))


    local n = #items
    do local ph = {} for _, it in ipairs(items) do ph[#ph + 1] = it.photo end W.writeExif(ph) end
    for i = 1, n, 25 do
      if progress:isCanceled() then return end
      local fp = io.open(LrPathUtils.child(W.tmp, 'partia.tsv'), 'w')
      for j = i, math.min(i + 24, n) do fp:write(items[j].path, '\n') end
      fp:close()
      W.run('prep ' .. W.q(LrPathUtils.child(W.tmp, 'partia.tsv')))
      progress:setPortionComplete(math.min(i + 24, n), n)
      progress:setCaption(W.t('Analizuję zdjęcia: ', 'Analyzing photos: ') .. math.min(i + 24, n) .. ' / ' .. n .. ' (' .. math.floor(100 * math.min(i + 24, n) / n) .. '%)')
    end
    local list = LrPathUtils.child(W.tmp, 'lista.tsv')
    local fl = io.open(list, 'w')
    for _, it in ipairs(items) do fl:write(it.path, '\n') end
    fl:close()
    local outp = LrPathUtils.child(W.tmp, 'poprawki.tsv')
    progress:setCaption(W.t('Liczę poprawki…', 'Calculating adjustments…'))
    local okRun, txt = W.run('predict ' .. W.q(list) .. ' ' .. W.q(outp))
    if not okRun then LrDialogs.message(W.t('Lenslie Styl – błąd', 'Lenslie Styl – error'), txt, 'critical') return end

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
    W.remember(items, sesja)

    local coll
    if props.flag and #flagged > 0 then
      catalog:withWriteAccessDo('Lenslie Styl: kolekcja', function()
        coll = catalog:createCollection(KOLEKCJA, nil, true)
        coll:removeAllPhotos()
        coll:addPhotos(flagged)
      end, { timeout = 60 })
    end
    progress:done()

    -- pole „Lenslie Styl” w metadanych zdjęcia
    local marks = {}
    for _, it in ipairs(items) do
      local d = delta[it.path]
      if d then
        local z = {}
        if props.exp then z[#z + 1] = (d.e >= 0 and '+' or '') .. fmt(d.e, 2) .. ' EV' end
        if props.wb then z[#z + 1] = (d.t >= 0 and '+' or '') .. math.floor(d.t + 0.5) .. ' K' end
        marks[#marks + 1] = { photo = it.photo, stan = W.t('Dopasowane ', 'Matched ') .. os.date('%d.%m.%Y'), zmiana = table.concat(z, ', ') }
      end
    end
    W.mark(catalog, marks)
    pcall(function() LrDialogs.showBezel(W.t('Lenslie Styl: dopasowano ', 'Lenslie Styl: matched ') .. W.zdjec(done), 3) end)

    -- podsumowanie w kafelkach
    local f2 = LrView.osFactory()
    local function tile(t, v, sub)
      return f2:group_box { title = t, f2:static_text { title = v, font = '<system/bold>', width_in_chars = 14 }, f2:static_text { title = sub or ' ', font = '<system/small>', width_in_chars = 14 } }
    end
    local hist = {}
    local ht = (import 'LrFileUtils').readFile(LrPathUtils.child(W.app, 'historia.tsv')) or ''
    for line in ht:gmatch('[^\n]+') do local pr = line:match('^[^\t]*\t[^\t]*\t[^\t]*\t[^\t]*\t([^\t]*)'); if pr then hist[#hist + 1] = pr .. '%' end end
    local last = {}
    for i = math.max(1, #hist - 3), #hist do last[#last + 1] = hist[i] end
    local rows = {
      f2:row {
        tile(W.t('Ekspozycja', 'Exposure'), props.exp and (fmt(emin) .. ' … +' .. fmt(emax)) or '–', 'EV'),
        tile(W.t('Balans bieli', 'White balance'), props.wb and (math.floor(tmin) .. ' … +' .. math.floor(tmax)) or '–', 'K'),
        tile(W.t('Do sprawdzenia', 'To review'), tostring(coll and #flagged or 0), W.t('zdjęć', 'photos')),
        tile(W.t('Poprzednie wesela', 'Previous weddings'), #last > 0 and table.concat(last, ' · ') or '–', W.t('trafione', 'hit rate')),
      },
    }
    if props.skin ~= '' or props.teeth ~= '' or props.bg ~= '' then
      rows[#rows + 1] = f2:static_text { title = W.t('Maski AI (skóra, zęby, tło): w Library zaznacz całą sesję (Cmd+A) i wybierz Photo → Develop Settings → Update AI Settings (Option+Cmd+U).', 'AI masks (skin, teeth, background): in the Library module, select all photos of the wedding (Cmd+A) and choose Photo → Develop Settings → Update AI Settings (Option+Cmd+U).'), width_in_chars = 64, height_in_lines = 2 }
    end
    rows[#rows + 1] = f2:static_text { title = prefs.exportOn and W.t('Po obróbce po prostu wyeksportuj sesję – program nauczy się sam.', 'After editing, just export the wedding – Lenslie Styl will learn on its own.') or W.t('Po obróbce wyeksportuj sesję. Żeby eksport uczył program, ustaw raz naukę w presecie eksportu (File → Plug-in Manager → Lenslie Styl → „Nauka po eksporcie”).', 'After editing, export the wedding. To learn on export, add learning to your export preset once (File → Plug-in Manager → Lenslie Styl → “Learn on export”).'), width_in_chars = 64, height_in_lines = 2, font = '<system/small>' }
    local view2 = f2:column {
      spacing = f2:control_spacing(),
      f2:row {
        spacing = f2:label_spacing(),
        f2:picture { value = _PLUGIN:resourceId('logo.png') },
        f2:column { f2:static_text { title = W.t('Dopasowano ', 'Matched ') .. done .. W.t(' z ', ' of ') .. W.zdjec(n), font = '<system/bold>' }, f2:static_text { title = sesja } },
      },
      f2:column(rows),
    }
    local r = LrDialogs.presentModalDialog { title = W.t('Lenslie Styl – gotowe', 'Lenslie Styl – done'), contents = view2, actionVerb = coll and W.t('Pokaż do sprawdzenia', 'Show photos to review') or 'OK', cancelVerb = coll and W.t('Zamknij', 'Close') or '< exclude >' }
    if coll and r == 'ok' then catalog:setActiveSources { coll } end
  end)
end)
