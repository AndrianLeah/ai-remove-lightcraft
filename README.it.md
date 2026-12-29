<p align="center">
  <a href="https://andrianleah.github.io/ai-remove-lightcraft/it/"><picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="assets/marketing/readme-raccoon-still.webp">
    <img src="assets/marketing/readme-raccoon.webp" width="100%" alt="Un procione inciso si affaccia da una cornice intagliata con la foto di un cortile di Pompei. Prende dalla foto tre visitatori, prima due e poi uno, e li lascia su due nuvole di carta. Il cortile resta, senza nessuno.">
  </picture></a>
</p>

<h1 align="center">AI Remove</h1>

<p align="center"><strong>Prende le cose. Mai le tue foto.</strong><br>
Toglie persone, corde e auto parcheggiate dalle tue foto, dentro <a href="https://github.com/storytold/lightcraft">LightCraft</a> e <a href="https://github.com/emmertex/chromaforge">Chromaforge</a>.<br>
Tutto sul tuo computer. Entra un RAW, esce un RAW.</p>

<p align="center">
  <a href="https://github.com/AndrianLeah/ai-remove-lightcraft/releases/latest"><strong>Scarica per Windows, macOS o Linux</strong></a> ·
  <a href="https://andrianleah.github.io/ai-remove-lightcraft/it/">Gioca con il procione</a> ·
  <a href="GUIDE.it.md">Guida</a> ·
  <a href="README.md">English</a>
</p>

<p align="center">
  <a href="https://github.com/AndrianLeah/ai-remove-lightcraft/actions/workflows/ci.yml"><img src="https://github.com/AndrianLeah/ai-remove-lightcraft/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/AndrianLeah/ai-remove-lightcraft/releases/latest"><img src="https://img.shields.io/github/v/release/AndrianLeah/ai-remove-lightcraft?sort=semver&amp;label=release&amp;color=f5c518" alt="Ultima versione"></a>
  <a href="https://github.com/AndrianLeah/ai-remove-lightcraft/releases"><img src="https://img.shields.io/github/downloads/AndrianLeah/ai-remove-lightcraft/total?color=f5c518" alt="Download"></a>
  <a href="LICENSE.txt"><img src="https://img.shields.io/github/license/AndrianLeah/ai-remove-lightcraft?color=0b0b0c" alt="Licenza MIT"></a>
</p>

<p align="center"><em>Non ufficiale: non è fatto, sponsorizzato né approvato dal team di ArtCraft, che sviluppa LightCraft, né da chi sviluppa Chromaforge.</em></p>

## Cosa gli piace prendere

Chi entra nell'inquadratura, quello che c'era parcheggiato. Il tuo soggetto resta dov'è.

<table>
  <tr>
    <th width="50%">Prima</th>
    <th width="50%">Dopo</th>
  </tr>
  <tr>
    <td><img src="site/img/queue-before-1200.webp" alt="Una strada lastricata di Pompei, con una lunga coda di visitatori lungo il muro a sinistra"></td>
    <td><img src="site/img/queue-1200.webp" alt="La stessa strada, vuota: il muro e il marciapiede continuano dov'era la coda"></td>
  </tr>
  <tr>
    <td colspan="2"><strong>Una coda intera.</strong> Pompei.</td>
  </tr>
  <tr>
    <td><img src="site/img/square-before-1200.webp" alt="Lo spiazzo di ghiaia nei giardini di Schönbrunn, a Vienna, con decine di persone a passeggio"></td>
    <td><img src="site/img/square-1200.webp" alt="Lo stesso spiazzo senza nessuno, fino alla fontana del Nettuno"></td>
  </tr>
  <tr>
    <td colspan="2"><strong>Tutti quelli a passeggio.</strong> Vienna.</td>
  </tr>
  <tr>
    <td><img src="site/img/rope-before-1200.webp" alt="Un bancone di pietra a Pompei dietro un cordone con il suo paletto, e un visitatore al bordo sinistro"></td>
    <td><img src="site/img/rope-1200.webp" alt="Lo stesso bancone, intero, senza il cordone, il paletto e il visitatore"></td>
  </tr>
  <tr>
    <td colspan="2"><strong>Un cordone e il suo paletto.</strong> Pompei.</td>
  </tr>
  <tr>
    <td><img src="site/img/cars-before-800.webp" alt="Il muro di pietra di un castello, con tre auto parcheggiate davanti"></td>
    <td><img src="site/img/cars-800.webp" alt="Lo stesso muro senza le auto: le pietre arrivano fino a terra"></td>
  </tr>
  <tr>
    <td colspan="2"><strong>Tre auto parcheggiate.</strong> Molise.</td>
  </tr>
</table>

Foto vere, e risultati senza ritocchi a mano. Le prime tre le ha fatte RORem, il modello predefinito di AI Remove; le
auto Qwen-Image.

### Guarda più da vicino

<table>
  <tr>
    <td width="50%"><img src="site/img/lens-before.webp" alt="Prima: due visitatori davanti a un vecchio muro intonacato, tra due colonne"></td>
    <td width="50%"><img src="site/img/lens-after.webp" alt="Dopo: lo stesso muro senza di loro, con le crepe, le macchie e l'intonaco caduto"></td>
  </tr>
</table>

È di nuovo la foto del procione, con i pixel veri del file. FLUX Fill ha disegnato quattro varianti di quel muro, e
questa è la terza. Sul [sito](https://andrianleah.github.io/ai-remove-lightcraft/it/) lo puoi guardare tutto con una
lente.

## Perché tenerlo in casa

- **Entra un RAW, esce un RAW.** Il risultato è un DNG che continui a sviluppare come un RAW qualsiasi, impilato
  sull'originale e con lo stesso sviluppo. JPEG, PNG, TIFF, WebP, HEIC e AVIF tornano come copia nel loro formato.
- **Le tue foto restano a casa.** I modelli girano sul tuo computer. Non carica nulla, non c'è abbonamento, e per usarlo
  non serve un account.
- **Funziona senza internet.** Internet serve per installarlo. Poi cerca solo una nuova versione, al massimo una volta
  al giorno, e puoi spegnere anche quello.
- **L'originale non cambia mai.** Ogni rimozione resta in un piccolo progetto accanto alla foto: torna quando vuoi e
  scegli un'altra variante.
- **Gratis e a codice aperto**, su Windows, macOS e Linux, in italiano e in inglese.

## Tre passi

1. **Scegli una foto** in LightCraft o Chromaforge e premi **Ctrl+Shift+X** (**Cmd+Shift+X** su Mac).
2. **Clicca ciò che deve sparire.** Oppure scrivilo, in inglese: "people" seleziona tutte le persone.
3. **Premi Invio**, scegli la variante che preferisci, salva.

![La finestra di AI Remove: il cortile con il contorno dei visitatori tolti, e quattro varianti tra cui scegliere](site/img/window-it-1584.webp)

Su Windows si apre un piccolo pannello accanto all'app, che lavora sulla maschera che selezioni lì; il suo pulsante
**Finestra intera** apre la finestra qui sopra. Su macOS e Linux si apre direttamente la finestra.

## Non prende solo le persone

- **Anche le ombre.** *Includi l'ombra* trova l'ombra di ciò che hai selezionato e porta via anche quella.
- **I riflessi nel vetro.** Hai scattato attraverso una vetrina? Il riflesso si toglie dai valori del RAW stesso: niente
  viene ridisegnato, e resta ogni dettaglio. I veli e i riflessi morbidi vanno via meglio; uno nitido e luminoso solo in
  parte.
- **Cavi, pali e ringhiere.** Le cose lunghe e sottili si riempiono un pezzo alla volta, vicino alla risoluzione della
  foto, così non lasciano una striscia sfocata.
- **Qualcosa di nuovo al loro posto.** Seleziona un punto e scrivi, in inglese, "a wooden bench": FLUX Fill disegna una
  panchina con la luce e la messa a fuoco della foto, dentro il RAW.
- **Anche da solo.** Apre le foto senza LightCraft o Chromaforge sullo schermo, lavora dalla riga di comando, e il tuo
  [assistente AI](mcp/README.md) può installarlo e usarlo per te.

Nella [guida](GUIDE.it.md) c'è tutto: il pannello, le scorciatoie, le impostazioni, i problemi frequenti.

## Quale scheda video hai?

Ogni modello ha il suo mestiere, e il menu dice per cosa va bene ciascuno e per cosa no. Quali puoi usare lo decide la
memoria della tua scheda:

| Modello | Per cosa va bene | Memoria della scheda | Download | Lavori pagati |
|---|---|---|---|---|
| **LaMa** | Cose piccole su sfondi semplici, cavi | nessuna: basta il processore | 0,2 GB | sì |
| **RORem** (predefinito) | Persone e oggetti | 8 GB | 11,6 GB | sì |
| **DAI** | Riflessi nel vetro | 8 GB | 5,7 GB | sì |
| **FLUX Fill** | Architettura, aree grandi, disegnare qualcosa di nuovo | 12 GB | 16,4 GB | no |
| **Qwen-Image** | Persone davanti a gradini, colonne, ringhiere | 16 GB, NVIDIA o AMD | 14,4 GB | no |

Installi solo quelli che vuoi. Su una Radeon RX 7800 XT (16 GB) una variante richiede circa 7 secondi con RORem e 30 con
Qwen-Image; con 12 GB o meno, RORem ne richiede circa 10. [Tutto sui modelli](GUIDE.it.md#i-modelli).

- **Windows 10 o 11** con NVIDIA, AMD Radeon RX 7000 o 9000, o Intel Arc. **Mac** con chip Apple, da macOS 12 in poi.
  **Linux** x86-64 con NVIDIA o AMD.
- **Da 5 a 30 GB su disco**, secondo i modelli.

**Forse non fa per te se** il tuo Mac ha un processore Intel, se vuoi togliere persone senza una scheda video (lì solo
LaMa è utilizzabile), o se scatti in RAW e non vuoi installare LightCraft o Chromaforge: AI Remove legge i RAW con loro.

## Installazione

Scarica il pacchetto per il tuo sistema dall'**[ultima
versione](https://github.com/AndrianLeah/ai-remove-lightcraft/releases/latest)** ed estrailo. Poi:

| Sistema | Pacchetto | Avvia l'installer |
|---|---|---|
| **Windows** | `windows.zip` | Doppio clic su `Install on Windows.cmd`. Se compare "Windows ha protetto il PC", scegli *Ulteriori informazioni*, poi *Esegui comunque*: lo script non è firmato. |
| **macOS** | `macos.zip` | Nel Terminale scrivi `sh` e uno spazio, trascina `Install on Mac.command` nella finestra e premi Invio. Il doppio clic viene bloccato, perché lo script non è firmato da Apple; va bene anche *Impostazioni di Sistema > Privacy e sicurezza > Apri comunque*. |
| **Linux** | `linux.tar.gz` | In un terminale, in quella cartella: `sh "Install on Linux.sh"` |

L'installer riconosce la tua scheda video, ti chiede quali modelli vuoi e configura LightCraft, Chromaforge o entrambi.
Ci vogliono da 10 a 60 minuti, quasi tutti di download. Poi **riavvia LightCraft o Chromaforge una volta**, scegli una
foto e premi Ctrl+Shift+X.

FLUX Fill, e SAM 3 (la selezione con un clic) se nessuna delle due app ce l'ha già, si scaricano con un
[account gratuito di Hugging Face](GUIDE.it.md#sam-3-e-flux-token-di-hugging-face). Hai già qualcuno dei modelli?
[Usalo dov'è](GUIDE.it.md#modelli-che-hai-già).

Per aggiornarlo, lancia l'installer della nuova versione: tiene i modelli che hai. Per toglierlo, vedi
[Aggiornare e disinstallare](GUIDE.it.md#aggiornare-e-disinstallare).

## Domande, idee, problemi

- [Segnala un problema](https://github.com/AndrianLeah/ai-remove-lightcraft/issues), o proponi un'idea nelle
  [Discussions](https://github.com/AndrianLeah/ai-remove-lightcraft/discussions).
- Vuoi dare una mano, o aggiungere la tua lingua? Comincia da [CONTRIBUTING.md](CONTRIBUTING.md) (in inglese).
- A cosa si collega, e chi può comandare le app: [Privacy e sicurezza](GUIDE.it.md#privacy-e-sicurezza).

Se ti ha salvato una foto, una stella aiuta altri fotografi a trovarlo.

## Licenze

Il codice e l'icona hanno la [licenza MIT](LICENSE.txt). I modelli non sono inclusi: ognuno si scarica da chi lo
pubblica, con la sua licenza. Per i lavori pagati usa LaMa, RORem e DAI, alle loro condizioni; FLUX Fill, OSOR (quello
che trova le ombre) e Qwen-Image sono solo per uso non commerciale. È un riassunto, non un parere legale: i dettagli
sono in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
