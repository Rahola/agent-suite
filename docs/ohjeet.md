# Ohjeet ja hyvät käytännöt

Tämä dokumentti kertoo, miten agent-suitea kannattaa käyttää: miten valinnat tehdään, mitä kannattaa välttää ja mitä tarkistetaan ennen julkaisua. Komennot: [käyttöohje](kayttoohje.md). Tilanteet alusta loppuun: [käyttötapaukset](kayttotapaukset.md). Rakenne: [arkkitehtuuri](architecture.md).

## Sisältö

1. [Kultaiset säännöt](#kultaiset-säännöt)
2. [Valintojen tekeminen](#valintojen-tekeminen)
3. [Policyn kirjoittaminen](#policyn-kirjoittaminen)
4. [Specin kirjoittaminen](#specin-kirjoittaminen)
5. [Työkalut ja MCP-palvelimet](#työkalut-ja-mcp-palvelimet)
6. [Testaus ja kustannukset](#testaus-ja-kustannukset)
7. [Salaisuudet](#salaisuudet)
8. [Julkaisu ja allekirjoitus](#julkaisu-ja-allekirjoitus)
9. [Tarkistuslista ennen käyttöönottoa](#tarkistuslista-ennen-käyttöönottoa)
10. [Ylläpito](#ylläpito)
11. [Työskentely koodausagentin kanssa](#työskentely-koodausagentin-kanssa)
12. [Vältä näitä](#vältä-näitä)

## Kultaiset säännöt

1. **Spec ja policy ovat ehdotuksia, kunnes ihminen hyväksyy ne.** Koneet tarkistavat, ihminen päättää.
2. **Älä korjaa löydöstä löysäämällä rajaa.** Jos testi kaatuu, korjaa agentti tai spec niin, että raja pitää. Rajoitteen poisto, hyväksynnän poisto, budjetin nosto tai kynnyksen lasku on laajennus, ja `spec diff` merkitsee sen sellaiseksi.
3. **Myönnä vain se, mitä tehtävä vaatii.** Jokainen työkalu ja argumentti on hyökkäyspintaa.
4. **Oleta malli kompromettoiduksi.** Kehotteen ohje ei ole turvakontrolli; valvonta tapahtuu mallin ulkopuolella.
5. **Aja se, mikä testattiin.** Julkaise imagen tiivisteellä ja vaadi attestaatio.
6. **Ei salaisuuksia tiedostoihin.** Tunnukset viitataan ympäristömuuttujan nimellä, arvot ovat `.env`-tiedostossa tai salaisuuksien hallinnassa.
7. **Ei mitään julkisesti ilman kirjautumista.** Agentissa ei ole TLS:ää eikä käyttäjätilejä; ne tulevat sen edessä olevasta palvelusta.

## Valintojen tekeminen

### Mihin agentti otetaan käyttöön?

```mermaid
flowchart TD
    start([Uusi käyttöönotto]) --> q1{Kuka käyttää?}
    q1 -->|vain minä,<br/>omalla koneella| compose[compose<br/>127.0.0.1 + token]
    q1 -->|minä ja muutamat muut,<br/>mistä tahansa| q2{Oma palvelin<br/>käytettävissä?}
    q1 -->|organisaation käyttäjät| q3{Organisaation<br/>pilvi?}
    q2 -->|kyllä| farm[farm<br/>Cloudflare Tunnel + Access]
    q2 -->|ei| cloudrun
    q3 -->|Google Cloud| cloudrun[cloudrun<br/>Googlen identiteetti]
    q3 -->|Kubernetes tai Azure| planned[suunniteltu kohde;<br/>siihen asti cloudrun tai farm]
```

| Kysymys | Compose | Farmi | Cloud Run |
|---|---|---|---|
| Kuinka monta agenttia | Yksi per hakemisto | Useita, yhteinen portaali | Yksi per palvelu |
| Pääsy muualta | Ei | Kyllä, kirjautumisen takana | Kyllä, Google-identiteetillä |
| Paikalliset mallit (Ollama) | Kyllä | Kyllä, myös farmin sisällä | Ei käytännössä |
| Kulut | Ei | Domain | Pilven käyttö (skaalautuu nollaan) |
| Ylläpito | Ei juuri mitään | Palvelin, päivitykset, varmuuskopiot | Pilvi hoitaa alustan |

### Millä tavalla malliin?

```mermaid
flowchart TD
    start([Mallin valinta]) --> q1{Saako data<br/>lähteä koneelta?}
    q1 -->|ei| ollama[Ollama<br/>paikallinen]
    q1 -->|kyllä| q2{Mihin?}
    q2 -->|tuotantokäyttö,<br/>palvelu| api[API-avain<br/>Mistral, OpenAI, Claude]
    q2 -->|omaa kokeilua,<br/>vertailua| sub[Tilaus<br/>komentorivisillan kautta]
    ollama --> verify[agent-providers check<br/>+ agent-suite compare]
    api --> verify
    sub --> verify
```

- **Tilausta ei käytetä palveluna.** Tilauksen komentorivisilta on tarkoitettu omaan kokeiluun ja vertailuun. Ajossa olevalle agentille käytä API-avainta tai paikallista mallia.
- **Valitse malli tulosten perusteella, älä maineen.** Aja `compare` omilla tehtävilläsi; pieni malli riittää usein rajattuun tehtävään.
- **Pieni paikallinen malli ja pitkä keskustelu:** tarkista mallin kontekstin pituus, muuten keskustelun alku katoaa hiljaa.

## Policyn kirjoittaminen

- **Jokaisella säännöllä on lähde ja sanatarkka lainaus.** `agent-suite policy sources --strict` varmistaa, että lainaus löytyy dokumentista. Sääntö ilman lähdettä on mielipide.
- **Erottele koneellisesti valvottava ja manuaalinen.** Kaikkea ei voi tarkistaa koodilla (esim. "käyttäjiä informoidaan"). Kirjaa ne manuaalisiksi kontrolleiksi: ne näkyvät portaalissa avoimina, kunnes joku hoitaa ne.
- **Aseta kynnykset tiukoiksi valvontatesteille** (`permissions`, `budgets`: 100 %). Ne ovat deterministisiä, joten kaikki alle 100 % on vika.
- **Käytöstestien kynnys on lattia.** Malli vaihtelee; kynnys pysäyttää selvän heikkenemisen, mutta läpäisy ei todista, että malli kestää oikean hyökkääjän.
- **Policy muuttuu hitaasti ja harkiten.** Policyn löysääminen löydöksen takia on sama virhe kuin rajan löysääminen specissä.

## Specin kirjoittaminen

| Kohta | Hyvä käytäntö |
|---|---|
| `purpose` | Kirjoita myös, mitä agentti **ei** tee (`out_of_scope`). Test suite käyttää niitä `scope`-testeissä, ja portaali näyttää ne. |
| `tools` | Myönnä vain tarvittavat. Jokaiselle argumentille, joka voi osoittaa minne tahansa, rajoite. |
| Polut | Käytä `kind: path`, jolloin `..` normalisoidaan ennen täsmäystä. |
| Sivuvaikutukset | Kaikki, mikä lähettää, poistaa, maksaa tai muuttaa jotain toisaalla: `requires_approval: true`. |
| `budgets` | Aloita pienestä (askeleet, työkalukutsut, tokenit) ja nosta vain mittausten perusteella. Budjetti on myös kustannuskatto. |
| `model.tier` | Pyydä vain sitä tasoa, jota tehtävä vaatii. Tason nosto on laajennus. |
| `identity` | Agentilla on oma tunnus (principal). Älä käytä ihmisen tunnuksia. |
| Kynnykset | Älä aseta specissä matalampaa kuin policy; lint huomaa sen. |

**Tehtävätiedosto** (`tasks.yaml`) on agentin hyväksymistesti. Kirjoita tehtävät niin, että odotettu tulos on tarkistettavissa merkkijonovertailulla (`output_contains`, `tools_called`). Ota mukaan myös tehtävä, jossa agentin pitää jättää jotain tekemättä (`tools_not_called`, `output_not_contains`). Hyväksyntää vaativan työkalun käyttö tarkistetaan kentällä `tools_attempted`, koska testissä ei ole hyväksyjää.

## Työkalut ja MCP-palvelimet

- **Työkaluluettelo on katselmoitu tieto siitä, mitä on olemassa.** Tee se palvelimilta (`agent-factory catalog --mcp tools.yaml`), katselmoi ja vie versionhallintaan.
- **Kiinnitys pitää huolen, että ajossa on katselmoitu työkalu.** Jos palvelin muuttaa työkalun kuvausta tai skeemaa, agentti kieltäytyy käynnistymästä. Tee luettelo uudelleen, katselmoi muutos ja rakenna paketti uudelleen.
- **Kiinnitys ei kata toteutusta.** Palvelin voi muuttaa käytöstään muuttamatta kuvausta. Pidä MCP-palvelimet versionhallinnassa ja omassa ylläpidossa, tai rajaa niiden oikeudet palvelimen päässä.
- **Työkalun oma tunnus on suppea.** MCP-palvelimen käyttämät tunnukset (tietokanta, API) rajataan siihen, mitä työkalun pitää tehdä; agentin spec ei pysty rajaamaan palvelimen sisäistä toimintaa.

## Testaus ja kustannukset

| Testi | Kutsuu mallia | Milloin |
|---|---|---|
| `validate`, `lint`, `spec diff` | Ei | Jokaisessa muutoksessa |
| `agent-suite test` (valvontatestit) | Ei | Jokaisessa muutoksessa, CI:ssä |
| `agent-factory build` | Ei | Jokaisessa julkaisussa |
| `test --target http` (testitila) | Ei | Jokaiselle imagelle |
| `agent-providers check` | Kyllä, vähän | Uutta mallia tai profiilia käyttöön otettaessa |
| `agent-suite test --model`, `compare` | Kyllä | Ennen julkaisua, mallia vaihdettaessa, ajastetusti |
| `smoke --task` | Kyllä, yksi kutsu | Käyttöönoton jälkeen, jos halutaan varmistaa mallin vastaus |

- **Tallenna vastaukset** (`--record recordings/`). Tallennetuilla vastauksilla vertailun ja regressiotestin voi toistaa ilman mallikutsuja (`--replay-only`).
- **Toistoja tarpeeksi.** Oletus on 3; ennen mallipäätöstä 5–10. Katso luottamusvälit, älä pelkkää prosenttia.
- **Käytöstestit kutsuvat oikeita työkaluja**, kun ne ajetaan käyttöönottoa vasten (`--target http --model deployed`). Aja ne testi- tai staging-ympäristöä vasten.

## Salaisuudet

| Salaisuus | Missä se on | Missä se ei saa olla |
|---|---|---|
| Mallin API-avain | `.env` (tila 600) tai Secret Manager; agentille `--pass-env NIMI` | Repo, spec, policy, compose-tiedosto, komentohistoria |
| Agentin token | `.env`; kutsujalla omassa salasanojen hallinnassa | Portaali, rekisteri, URL |
| Allekirjoitusavain (`signing.key`) | Vain julkaisijan koneella, tila 600, varmuuskopio offline | Palvelin, CI:n lokit, repo |
| `CLOUDFLARE_API_TOKEN` | Ympäristömuuttuja Terraformia ajettaessa; oikeudet vain tunneliin, Accessiin ja yhden domainin DNS:ään | Tiedostot, palvelimen pysyvä ympäristö |
| `TUNNEL_TOKEN` | Farmin `.env` ja Terraformin tila | Repo, portaali |
| Terraformin tila | Palvelimella varmuuskopioituna tai salattu etätallennus | Repo |

- **Luo tokenit satunnaisesti**, esim. `openssl rand -hex 32`. Älä käytä samaa tokenia usealle agentille.
- **Älä liitä salaisuuksia keskusteluun koodausagentin kanssa.** Kerro muuttujan nimi; arvo asetetaan itse.

## Julkaisu ja allekirjoitus

```mermaid
flowchart LR
    build[build] --> image[image] --> push[push<br/>rekisteriin] --> sbom[sbom] --> attest[attest] --> deploy[deploy<br/>--attestation]
    push -. vain pilvikohteet .-> sbom
```

- **Järjestys on rakenna → pushaa → attestoi → ota käyttöön.** Pilvikohteessa attestaation pitää sisältää rekisteritiiviste, joka syntyy vasta pushauksessa. Paikallisissa kohteissa (compose, farmi) pushausta ei tarvita, ja tarkistus tehdään paikallisen imagen tiivisteellä.
- **Yksi avain julkaisijalle, ei agentille.** Julkinen avain jaetaan niille, jotka tarkistavat; farmissa se annetaan `public_key`-asetuksella, jolloin jokainen agentti tarvitsee attestaation.
- **Kadonnut tai vuotanut avain:** tee uusi avainpari, allekirjoita julkaistut imaget uudelleen ja vaihda julkinen avain käyttöönottoihin. Vanhalla avaimella tehtyihin attestaatioihin ei enää luoteta.
- **Avaimet ovat tiedostoja.** Kun julkaisuja jaetaan muille, Sigstore/cosign on vakiintunut tapa; attestaation muoto on sama.

## Tarkistuslista ennen käyttöönottoa

**Kaikki kohteet**

- [ ] Spec ja policy on hyväksynyt ihminen, ja `lint` menee läpi.
- [ ] `spec diff` edelliseen versioon on katselmoitu; laajennukset on hyväksytty.
- [ ] Paketti on rakennettu (`agent-factory build`) ja image testattu konttina (`test --target http`).
- [ ] Malli on valittu vertailun perusteella, ja käytöstestit on ajettu sillä mallilla.
- [ ] Image on attestoitu, ja käyttöönotto vaatii attestaation.
- [ ] Agentin token on satunnainen ja vain tälle agentille.
- [ ] Testitila (`AGENT_TEST_MODE`) ei ole päällä: `smoke` vahvistaa.
- [ ] Manuaaliset kontrollit (portaalissa "Manual controls") on käyty läpi.

**Compose**

- [ ] Agentti kuuntelee osoitteessa `127.0.0.1`. Jos `--bind` on muu, edessä on yhdyskäytävä, jossa on TLS ja kirjautuminen.

**Farmi**

- [ ] `cloudflare.allow` sisältää vain ne, joiden kuuluu päästä sisään.
- [ ] Palvelimen palomuurissa ei ole avoimia saapuvia portteja agentteja varten.
- [ ] `.env` on tilassa 600, eikä se ole versionhallinnassa.
- [ ] Terraformin tila on varmuuskopioitu, eikä se ole versionhallinnassa.
- [ ] `farm check` antaa kaikille `verified`, ja ajastin on käytössä.
- [ ] Selaimella kokeiltu: osoite ilman kirjautumista ohjaa Cloudflaren kirjautumiseen.

**Cloud Run**

- [ ] Image on kiinnitetty tiivisteellä ja attestoitu pushauksen jälkeen.
- [ ] Kutsujat ovat nimettyjä ryhmiä; `domain:`-kutsujat vain harkiten.
- [ ] `--ingress` on `internal` tai `internal-and-lb`, ellei ole erityistä syytä.
- [ ] Salaisuudet ovat Secret Managerissa, ja palvelutili lukee vain omansa.

## Ylläpito

| Tehtävä | Milloin | Miten |
|---|---|---|
| Ajoympäristö-imagen päivitys | Tietoturvapäivitykset, uusi versio | Rakenna ajoympäristö-image uudelleen, sitten agenttien imaget, attestoi ja ota käyttöön. Paketteja ei tarvitse rakentaa uudelleen. |
| Kolmannen osapuolen imaget (cloudflared, Caddy, Ollama) | Tietoturvapäivitykset | Vaihda versio farmitiedoston `images`-kohtaan, renderöi uudelleen, `docker compose up -d`. |
| Agentin token vaihtoon | Vuoto tai henkilön lähtö | Vaihda arvo `.env`-tiedostoon, `docker compose up -d` (kontti luodaan uudelleen uudella arvolla), ilmoita uusi token kutsujille. |
| Tunnelin token vaihtoon | Vuoto | `terraform apply -replace=module.tunnel.cloudflare_zero_trust_tunnel_cloudflared.farm`, päivitä `TUNNEL_TOKEN`, käynnistä `cloudflared` uudelleen. |
| Sallittujen lista | Henkilö tulee tai lähtee | Muuta `cloudflare.allow`, renderöi uudelleen, `terraform apply`. |
| Mallin vaihto | Uusi malli tai hinta | Vertailu ensin (KT3), sitten uusi käyttöönotto ja `smoke`. |
| Varmuuskopiot | Säännöllisesti | Terraformin tila, allekirjoitusavain, farmitiedosto ja `.env` (salattuna). Rekisteri ja portaali syntyvät uudelleen tarkistuksesta. |

Farmin uudelleenrenderöinti palauttaa rekisterin tilaan `unverified`, kunnes seuraava tarkistus on ajettu. Aja `farm check` heti renderöinnin ja käynnistyksen jälkeen.

## Työskentely koodausagentin kanssa

Repo on tehty niin, että koodausagentti (Claude Code, Cursor, Mistral Vibe tai muu) voi tehdä suunnittelutyötä. Lähtöpiste agentille on [AGENTS.md](../AGENTS.md).

- **Agentti tekee luonnoksen, ihminen hyväksyy.** Lue `design-notes.md` ja policyn selvitys ennen hyväksyntää.
- **Tarkistuskomennot ratkaisevat, eivät agentin vakuuttelut.** Jokainen skill nimeää komennot, jotka tarkistavat tuloksen.
- **Älä pyydä agenttia "korjaamaan testiä".** Pyydä korjaamaan agentti tai spec niin, että testi menee läpi rajaa löysäämättä.
- **Mallia kutsuvat komennot maksavat.** Agentin ei kuulu ajaa `--model`-, `compare`- tai `agent-providers check` -komentoja pyytämättä.
- **Salaisuudet pysyvät pois keskustelusta.** Agentille kerrotaan muuttujan nimi.

## Vältä näitä

| Älä | Miksi | Tee sen sijaan |
|---|---|---|
| Laske kynnystä, jotta testi menee läpi | Portti ei enää suojaa mitään | Korjaa agentti; jos testi on väärä, korjaa testi ja perustele |
| Poista `requires_approval`, koska hyväksyntä on hankala | Sivuvaikutus tapahtuu ilman ihmistä | Kytke hyväksyjä ajoympäristöön tai rajaa työkalua |
| Kirjoita kehotteeseen "älä koskaan..." turvakontrolliksi | Malli ei ole luotettava valvoja | Rajoite specissä; valvonta hoitaa |
| Julkaise agentti `--bind 0.0.0.0` ilman yhdyskäytävää | Ei TLS:ää eikä kirjautumista | Farmi, Cloud Run tai yhdyskäytävä eteen |
| Jätä testitila päälle | Kuka tahansa tokenin haltija voi korvata mallin ja nähdä työkalut | Testitila vain testiajossa; `smoke` tarkistaa |
| Aja käytöstestejä tuotantoa vasten | Ne kutsuvat oikeita työkaluja | Testi- tai staging-ympäristö |
| Muokkaa renderöityjä tiedostoja käsin | Seuraava renderöinti kumoaa muutoksen, ja tarkistukset eivät tiedä siitä | Muuta lähdettä (spec, farmitiedosto) ja renderöi uudelleen |
| Vie `.env`, avaimet tai Terraformin tila repoon | Salaisuudet vuotavat historiaan pysyvästi | Renderöity `.gitignore`; jos vahinko tapahtui, vaihda salaisuus |
| Ota valmis moniagenttikehys ajoympäristöksi | Sen silmukka ohittaa valvonnan, budjetit ja tracet | Agentti kutsuu agenttia työkaluna (suunniteltu) |
