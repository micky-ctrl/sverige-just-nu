# Bubbeljakten

Öppna **[Bubbeljakten.html](Bubbeljakten.html)** i Chrome eller Edge med WebGL 2 och grafikacceleration. Bara den filen behövs för att spela. Bilder, 3D-grafik, ljudeffekter och musik fungerar offline.

## Så spelar du

Följ guldknapparna åt höger genom Svampskogen, Syateljén och Rotvalven. Rensa boet vid varje flagga för att komma vidare. Insekterna lyfter när de fångas och försvinner när bubblorna spricker. De största skalbaggarna kräver tre träffar.

| Kontroller | Handling |
| --- | --- |
| A och D eller vänster- och högerpil | Spring |
| Mellanslag, W eller uppåtpil | Hoppa. Tryck en gång till i luften för ett dubbelhopp. |
| Håll F eller vänster musknapp | Skjut bubblor. Räven siktar automatiskt. |
| Håll E eller höger musknapp | Använd insektssprejen nära drottningen när hon lyser grönt. |
| Esc eller P | Pausa och fortsätt |
| M | Slå på eller av ljudet |

På pekskärm finns knappar i spelbilden. Spela helst i liggande läge.

- Var femtonde guldknapp återställer ett saknat hjärta. Varje rensat bo ger också tillbaka ett hjärta.
- Spring under de tunna avsatserna eller dubbelhoppa upp från sidan för att samla knapparna ovanpå. I stridsrummen har du mest plats att hoppa i mitten.
- Spring över de röda trampolinerna. Spara dubbelhoppet tills du börjar falla för att nå andra sidan.
- Räven plockar automatiskt upp Dubbelpuff i Svampskogen och Trippelpuff i Syateljén. De ger två respektive tre bubblor som kan söka upp olika mål samtidigt.
- Insektssprejen finns i början av Rotvalven. Kackerlacksdrottningen föder tre kullar med fyra vågor i varje. Hoppa över stötvågorna och besegra alla ungar i kullen. När drottningen lyser grönt har du åtta sekunder på dig att gå nära och spreja. Om du missar chansen kommer en ny våg.
- Om du tappar alla fem hjärtan får du försöka igen vid en kontrollpunkt. Du behåller utrustning och avklarade bossfaser. Kontrollpunkterna gäller under pågående runda. När du avslutar rundan eller stänger fliken börjar nästa spel från början.

## Speltid och tester

Spelet har tolv sträckor med insektsbon följt av drottningens bo. I två automatiserade genomspelningar tog en hel runda 7 min 11 s respektive 7 min 32 s i spelets egen tid. Det finns ingen tidsgräns. Utforskning och omförsök kan göra en runda längre.

## Bygg och utveckla

Använd Node.js 22 och kör från mappen med den här filen.

- `node build.mjs` bygger om den fristående HTML-filen från index.html, style.css, src, assets och vendor.
- `node tests/play.mjs` testar passager och hopp vid alla 38 överhäng, fiendernas rörelser, uppgraderingar, skada, kontrollpunkter, bossens skydd och två hela rundor med simulerade knapptryckningar och fast tidssteg.
- `npm install` installerar Playwright Core för webbläsartester. Ange vid behov sökvägen till Chrome i miljövariabeln `CHROME_PATH`.
- `node tests/browser.mjs` öppnar offlinefilen med testläget `?test`, provar meny, styrning, paus, omstart och simulerad pekskärm samt kör igenom banorna med snabbspolning mellan skärmbilder. Bilderna hamnar i tests/output.

## Material

[Three.js r180 med RoundedBoxGeometry och BufferGeometryUtils](vendor/LICENSE) används under MIT-licensen. Startbilden och tre bakgrunder skapades med det inbyggda bildverktyget ImageGen. [Bildfiler och fullständiga bildinstruktioner](assets/prompts.md) finns i assets. Räven, insekterna, drottningen, föremålen, banorna och animationerna skapas i JavaScript. Ljudet genereras med Web Audio.
