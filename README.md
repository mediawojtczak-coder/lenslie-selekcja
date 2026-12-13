# Lenslie Selekcja

Program do szybkiej selekcji zdjęć ślubnych na Macu (podglądy z RAW-ów, serie, synchronizacja czasu aparatów, eksport wybranych z plikami .xmp).

Uruchomienie: dwuklik na `Lenslie Selekcja.app` (pierwszy raz: prawy przycisk → Otwórz). Kod programu leży w `Lenslie Selekcja.app/Contents/Resources`.
Program przy każdym starcie sprawdza `version.json` w tym repozytorium i sam pobiera nowszą wersję.

Repozytorium zawiera wyłącznie kod programu – żadnych zdjęć ani danych klientów.

## Lenslie Styl (folder `styl/`)

Program i wtyczka do Lightrooma, które obrabiają zdjęcia w stylu fotografa. Wtyczka przy dopasowaniu i nauce sprawdza `styl/version.json` i pobiera tylko zmienione pliki. Dane nauki (`dane.npz`, `model.pkl`, historia) zostają wyłącznie na komputerze fotografa i nigdy nie trafiają do repozytorium. Duży plik modelu `dino.onnx` nie jest aktualizowany automatycznie.
