return {
  LrSdkVersion = 10.0,
  LrSdkMinimumVersion = 6.0,
  LrToolkitIdentifier = 'pl.mediawojtczak.lensliestyl',
  LrPluginName = 'Lenslie Styl',
  LrInitPlugin = 'Start.lua',
  LrPluginInfoProvider = 'Informacje.lua',
  LrMetadataProvider = 'Metadane.lua',
  LrMetadataTagsetFactory = 'Tagset.lua',
  LrExportMenuItems = {
    { title = 'Lenslie Styl: Match selected photos…', file = 'Dopasuj.lua' },
    { title = 'Lenslie Styl: I\'m done editing – learn', file = 'Koniec.lua' },
    { title = 'Lenslie Styl: Learn from selected photos', file = 'Ucz.lua' },
    { title = 'Lenslie Styl: Learn from finished weddings…', file = 'KreatorMenu.lua' },
  },
  LrLibraryMenuItems = {
    { title = 'Lenslie Styl: Match selected photos…', file = 'Dopasuj.lua' },
    { title = 'Lenslie Styl: I\'m done editing – learn', file = 'Koniec.lua' },
    { title = 'Lenslie Styl: Learn from selected photos', file = 'Ucz.lua' },
    { title = 'Lenslie Styl: Learn from finished weddings…', file = 'KreatorMenu.lua' },
  },
  LrExportFilterProvider = {
    title = 'Lenslie Styl: learn on export',
    file = 'UczPoEksporcie.lua',
    id = 'lensliestyl_learn',
  },
  VERSION = { major = 1, minor = 15, revision = 0 },
}
