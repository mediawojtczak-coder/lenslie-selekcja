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
    { title = 'Lenslie Styl: Match Selected Photos…', file = 'Dopasuj.lua' },
    { title = 'Lenslie Styl: Done Editing – Learn', file = 'Koniec.lua' },
    { title = 'Lenslie Styl: Learn from Selected Photos', file = 'Ucz.lua' },
    { title = 'Lenslie Styl: Learn from Finished Weddings…', file = 'KreatorMenu.lua' },
  },
  LrLibraryMenuItems = {
    { title = 'Lenslie Styl: Match Selected Photos…', file = 'Dopasuj.lua' },
    { title = 'Lenslie Styl: Done Editing – Learn', file = 'Koniec.lua' },
    { title = 'Lenslie Styl: Learn from Selected Photos', file = 'Ucz.lua' },
    { title = 'Lenslie Styl: Learn from Finished Weddings…', file = 'KreatorMenu.lua' },
  },
  LrExportFilterProvider = {
    title = 'Lenslie Styl: Learn on Export',
    file = 'UczPoEksporcie.lua',
    id = 'lensliestyl_learn',
  },
  VERSION = { major = 1, minor = 15, revision = 1 },
}
