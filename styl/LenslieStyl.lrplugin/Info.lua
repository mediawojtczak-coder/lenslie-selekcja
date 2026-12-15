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
    { title = 'Lenslie Styl: dopasuj zaznaczone zdjęcia…', file = 'Dopasuj.lua' },
    { title = 'Lenslie Styl: skończyłem obróbkę – ucz się', file = 'Koniec.lua' },
    { title = 'Lenslie Styl: ucz się z zaznaczonych zdjęć', file = 'Ucz.lua' },
    { title = 'Lenslie Styl: naucz się z gotowych wesel…', file = 'KreatorMenu.lua' },
  },
  LrLibraryMenuItems = {
    { title = 'Lenslie Styl: dopasuj zaznaczone zdjęcia…', file = 'Dopasuj.lua' },
    { title = 'Lenslie Styl: skończyłem obróbkę – ucz się', file = 'Koniec.lua' },
    { title = 'Lenslie Styl: ucz się z zaznaczonych zdjęć', file = 'Ucz.lua' },
    { title = 'Lenslie Styl: naucz się z gotowych wesel…', file = 'KreatorMenu.lua' },
  },
  LrExportFilterProvider = {
    { title = 'Lenslie Styl: ucz się po eksporcie', file = 'UczPoEksporcie.lua', id = 'lensliestyl_learn' },
  },
  VERSION = { major = 1, minor = 10, revision = 0 },
}
