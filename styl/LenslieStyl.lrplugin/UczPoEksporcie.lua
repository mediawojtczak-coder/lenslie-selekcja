-- Akcja po eksporcie: gdy eksportujesz gotowe zdjęcia, program uczy się (w tle) na ich końcowych ustawieniach.
local W = require 'Wspolne'

return {
  postProcessRenderedPhotos = function(functionContext, filterContext)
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
    if #photos > 0 then
      local prefs = (import 'LrPrefs').prefsForPlugin()
      if not prefs.exportOn then
        prefs.exportOn = true
        pcall((import 'LrDialogs').showBezel, W.t('Lenslie Styl: nauka po eksporcie działa ✓', 'Lenslie Styl: learning on export works ✓'), 4)
      end
      local label = W.sessionName(photos[1]:getRawMetadata('path') or '')
      W.learnInBackground(photos, label)
    end
  end,
}
