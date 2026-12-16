-- Akcja po eksporcie: gdy eksportujesz gotowe zdjęcia, program uczy się (w tle) na ich końcowych ustawieniach.
-- Plik celowo nie ładuje innych modułów przy wczytaniu (Lightroom wczytuje go w oknie eksportu);
-- wspólny kod ładujemy dopiero w trakcie eksportu.

local function T(pl, en)
  local ok, W = pcall(require, 'Wspolne')
  if ok and W and W.t then return W.t(pl, en) end
  return pl
end

local P = {}

function P.sectionForFilterInDialog(f, propertyTable)
  return {
    title = 'Lenslie Styl',
    f:row {
      f:static_text {
        title = T('Po eksporcie Lenslie Styl uczy się (w tle) na ustawieniach eksportowanych zdjęć.',
          'After export, Lenslie Styl learns (in the background) from the settings of the exported photos.'),
        fill_horizontal = 1,
      },
    },
  }
end

function P.postProcessRenderedPhotos(functionContext, filterContext)
  local photos = {}
  for sourceRendition, renditionToSatisfy in filterContext:renditions() do
    local ok, pathOrMessage = sourceRendition:waitForRender()
    if ok then
      renditionToSatisfy:renditionIsDone(true, pathOrMessage)
      photos[#photos + 1] = sourceRendition.photo
    else
      renditionToSatisfy:renditionIsDone(false, pathOrMessage)
    end
  end
  if #photos == 0 then return end
  local ok, W = pcall(require, 'Wspolne')
  if not ok or not W then return end
  local prefs = (import 'LrPrefs').prefsForPlugin()
  if not prefs.exportOn then
    prefs.exportOn = true
    pcall((import 'LrDialogs').showBezel, W.t('Lenslie Styl: nauka po eksporcie działa', 'Lenslie Styl: learning on export works'), 4)
  end
  local label = W.sessionName(photos[1]:getRawMetadata('path') or '')
  W.learnInBackground(photos, label)
end

return P
