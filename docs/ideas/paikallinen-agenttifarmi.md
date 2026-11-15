# Suunnitelma: paikallinen agenttifarmi Cloudflaren takana

Tila: farmi, Cloudflare-moduuli ja ajastettu tarkistus on toteutettu ([ADR 0014](../adr/0014-agenttifarmi-cloudflaren-takana.md), `agent-factory farm`). Oma asennus ja käyttötapaukset ovat seuraavat askeleet. Kirjattu 15.11.2026.

Tavoite on saada kevyt versio pyörimään omalla palvelimella, julkaista portaali ja agentit hallitusti Cloudflare Tunnelin ja Accessin kautta, ja kerätä käytöstä ajatuksia siitä, mihin alustaa kannattaa käyttää. Pilvikohteet (Cloud Run, Kubernetes, Azure) odottavat, kunnes käyttötarkoitus on selvempi.

## Kokonaiskuva

```mermaid
flowchart LR
    user[Käyttäjä selaimella<br/>tai API-asiakas] --> access[Cloudflare Access<br/>kirjautuminen]
    access --> edge[Cloudflare-verkko]
    edge -. tunneli palvelimelta ulospäin .- cf
    subgraph server[Oma palvelin, ei avoimia saapuvia portteja]
        cf[cloudflared] --> portal[Portaali<br/>staattinen sivu]
        cf --> a1[Agentti 1]
        cf --> a2[Agentti 2]
        a1 --> llm[(Ollama tai<br/>mallin API)]
        a2 --> llm
        timer[Ajastettu tarkistus] --> reg[(Rekisteri)]
        reg --> portal
    end
```

- Palvelimelle ei avata yhtään saapuvaa porttia. `cloudflared` ottaa yhteyden Cloudflareen palvelimelta ulospäin.
- Kirjautuminen tapahtuu Cloudflare Accessissa ennen kuin pyyntö pääsee palvelimelle. Agenttien omat tokenit pysyvät lisäksi käytössä.
- Ollamaa ei julkaista tunneliin. Agentit käyttävät sitä sisäverkossa.

## Päätös: mihin repoon Cloudflaren Terraform kuuluu

Jaetaan kahteen paikkaan sen mukaan, onko kyse **uudelleenkäytettävästä osasta** vai **omasta asennuksesta**. Sama malli on jo käytössä Cloud Runissa ([ADR 0013](../adr/0013-pilvikohde-rekisteri-ja-allekirjoitus.md)).

| Mitä | Missä | Miksi |
|---|---|---|
| Terraform-moduuli: tunneli, DNS-tietueet ja Access-sovellukset farmin agenteille ja portaalille | **agent-suite** (factoryn mukana, kuten Cloud Run -moduuli) | Moduuli on geneerinen: kuka tahansa voi ottaa farmin käyttöön omalla domainillaan. Factory renderöi sen käyttöönottohakemistoon, ja CI tarkistaa sen `fmt`- ja `validate`-tarkistuksilla. |
| Oma asennus: domain, tilin ja zonen tunnisteet, kirjautujien sähköpostit, Terraformin tila | **Erillinen yksityinen repo** (esim. `homelab-infra`) | Nämä ovat yhden ympäristön tietoja eivätkä kuulu julkiseen työkaluun. Tila (`terraform.tfstate`) sisältää tunnelin salaisuuden, joten se ei kuulu kumpaankaan repoon. |

Erillinen repo on pieni: renderöity juuri (`main.tf`), muuttujatiedosto ilman salaisuuksia ja README. Moduuli päivittyy renderöimällä uudelleen agent-suiten uudemmalla versiolla.

**Terraformin tila:** alkuun paikallinen tila palvelimella, varmuuskopioituna. Jos asennusta hallitaan useammalta koneelta, tila siirretään etätallennukseen (esim. Cloudflare R2 S3-yhteensopivana backendinä). Tilaa ei koskaan commitoida.

## Cloudflare: mitä tarvitaan

Maksullista tilausta ei tarvita. Ainoa pakollinen kulu on domain.

| Mitä | Hinta | Huomio |
|---|---|---|
| Cloudflare-tili, Free-taso | 0 € | DNS ja tunneli |
| Cloudflare Tunnel (`cloudflared`) | 0 € | |
| Zero Trust Free (Access) | 0 € alle 50 käyttäjälle | Rekisteröinti pyytää yleensä maksutavan, vaikka hinta on 0 €. Lokit säilyvät noin vuorokauden. |
| Domain | noin 10–20 € vuodessa | Ks. alla |

Hinnat ja ehdot muuttuvat, joten tarkista ne rekisteröityessä.

**Domain.** Cloudflaren oma Registrar ei ole tukenut .fi-päätettä. Vaihtoehdot:

- .com, .dev tai vastaava suoraan Cloudflarelta: omakustannushinta, ja domain on heti Cloudflaren hallinnassa.
- .fi suomalaiselta rekisteröijältä, jonka jälkeen nimipalvelimet vaihdetaan Cloudflareen.

Älä käytä ilmaisia `trycloudflare.com`-pikatunneleita: niiden eteen ei saa Access-kirjautumista, joten palvelu olisi avoimesti internetissä.

### Käyttöönotto vaiheittain

1. **Tili.** Luo tili Cloudflaren hallintapaneelissa ja ota kaksivaiheinen tunnistautuminen heti käyttöön (My Profile → Authentication).
2. **Domain.** Rekisteröi Cloudflarelta (Domain Registration → Register Domains) tai lisää muualta hankittu (Add a domain → Free) ja vaihda rekisteröijällä nimipalvelimiksi Cloudflaren antamat kaksi palvelinta. Odota, että tila on *Active*.
3. **Zero Trust.** Avaa Zero Trust, valitse tiimin nimi (kirjautumisosoitteeksi tulee `<tiimi>.cloudflareaccess.com`) ja Free-taso.
4. **Kirjautumistapa.** Zero Trust → Settings → Authentication. Sähköpostin kertakoodi (One-time PIN) on valmiina ja riittää alkuun. GitHub-kirjautumisen voi lisätä myöhemmin.
5. **API-token Terraformille.** My Profile → API Tokens → Create Custom Token, oikeudet:
   - Account → Cloudflare Tunnel → Edit
   - Account → Access: Apps and Policies → Edit
   - Zone → DNS → Edit, rajattuna omaan domainiin

   Tallenna token salasanojen hallintaan ja palvelimella ympäristömuuttujaan `CLOUDFLARE_API_TOKEN`. Ei tiedostoon repossa.
6. **Tunnisteet.** Kirjaa ylös Account ID ja Zone ID (domainin Overview-sivulla). Ne eivät ole salaisuuksia, ja ne menevät asennusrepon muuttujatiedostoon.

Tunnelia, DNS-tietueita ja Access-sovelluksia **ei** tehdä käsin hallintapaneelissa. Terraform luo ne, jolloin asetukset ovat koodina ja toistettavissa.

### Palvelin

- Docker ja Docker Compose -lisäosa.
- Palomuurissa ei avata saapuvia portteja.
- Jos agentit ajetaan paikallisilla malleilla: Ollama asennettuna. GPU ja muistin määrä ratkaisevat, mitkä mallit ovat käyttökelpoisia; muuten käytetään mallin API:a (esim. Mistral).

## Mitä agent-suiteen pitää rakentaa

| Puute nyt | Ratkaisu |
|---|---|
| Compose-kohde ottaa käyttöön yhden agentin | `agent-factory farm`: yksi Compose-projekti, useita agentteja yhteisessä sisäverkossa, ei portteja palvelimen ulkoverkossa |
| Ei TLS:ää eikä kirjautumista | `cloudflared` farmin palveluna; Cloudflare-moduuli luo tunnelin, DNS:n ja Access-säännöt |
| Portaali on tiedosto | Kevyt staattinen palvelin (esim. Caddy) farmin palveluna |
| Rekisterin `verified` on hetkellinen | Ajastettu tarkistus (systemd-timer): rekisteri tarkistetaan esim. tunnin välein ja portaali päivitetään |
| Ollama-liitos ajamatta oikeaa palvelua vasten | Ajetaan palvelimella `agent-suite compare` paikallisilla malleilla ja kirjataan tulokset |

Toteutettu: agentit, portaali ja tarkistus on ajettu oikealla Dockerilla. Cloudflare-moduuli on tarkistettu `terraform validate` -tarkistuksella; `apply` ajetaan omassa asennuksessa. Käyttö: [agent-factory-paketin README](../../packages/agent-factory/README.md#agenttifarmi).

## Käyttötapaukset

### Skillien laadun testaus (esim. edgy-skills)

Test suite testaa skillejä **syötteenä**: testattavan skillin polku annetaan ajossa, eikä agent-suite riipu testattavasta reposta tai linkitä siihen.

- **Laukeaminen:** laukeaako skill kehotteissa, joissa pitää, ja jääkö se laukeamatta muissa. Mittaa kuvauskentän tarkkuutta.
- **Tehtävät:** skillin ohjeilla tehdään hyväksymistehtävät usealla mallilla (`compare`). Tulos kertoo, millä malleilla skill toimii ja missä se hajoaa.
- **Tietoturva:** injektio- ja spoof-testit skillin syötteillä, esim. käsiteltävään dokumenttiin piilotettu ohje.
- **Tuotos:** laaturaportti korjausehdotuksineen.

### Agenttifarmi

2–3 agenttia omalla palvelimella, portaalista löydettävissä Cloudflare Tunnelin kautta, kirjautuminen Accessilla.

### Työ (arkkitehtuuri)

- **ADR-katselmoija:** lukee arkkitehtuuripäätöksen ja vertaa sitä periaatteisiin ja aiempiin päätöksiin.
- **Governance → policy -demo julkisilla aineistoilla:** esim. EU:n tekoälyasetus ja julkishallinnon tekoälyohjeistus → Policy → agentti, joka hyväksytään tai hylätään policyn perusteella. Koko ketju ilman asiakasdataa.
- **Vaatimus → agentti -työpaja:** suunnitteluskill tekee kuvauksesta specin, factory rakentaa ja test suite antaa löydökset. Toimii livedemona.
- **Suomenkielinen mallivertailu:** sama tehtäväsarja paikallisilla ja API-malleilla; laatu, kustannus ja viive.

### Vapaa-aika

- **Muistiinpanoavustaja paikallisella mallilla:** kysymyksiä omista muistiinpanoista, data ei lähde koneelta.
- **Kotilabra-agentti:** lukuoikeus palvelimen tilaan (levyt, kontit, varmuuskopiot), viikkoraportti. Kirjoittavat toimet vain hyväksynnällä, jolloin hyväksyntäpolku tulee testattua oikeassa käytössä.
- **Uutiskooste valituista lähteistä:** syöte on vierasta sisältöä, joten injektiotestit ovat oikeasti relevantteja.

### Portfolio

- **Julkinen, vain luettava portaalinäkymä:** agenttikortit, testitulokset ja allekirjoitukset näkyvät, agentit pysyvät Accessin takana.
- **Ketju alusta loppuun yhdellä esimerkillä:** governance-dokumentti → policy → spec → build → testit → allekirjoitettu julkaisu → portaali. Siitä lyhyt video ja kirjoitus.
- **Skillien laaturaportti ja mallivertailu** julkaistuina tuloksina.
- **Kirjoitussarja ADR:ien pohjalta.**

## Järjestys

1. ~~**agent-suite:** farmi, Cloudflare-moduuli ja ajastettu rekisteritarkistus.~~ Tehty.
2. **Oma asennus:** Cloudflare-tili, domain ja token (yllä), palvelin, asennusrepo, ensimmäiset agentit ja Ollama-vertailut.
3. **agent-suite:** skillien testaus (laukeaminen, tehtävät usealla mallilla, injektiot, raportti), ja sillä ajetaan ensimmäinen ulkoinen skillikokoelma.
4. **Portfolio:** ketju alusta loppuun yhdellä esimerkillä, kun 1–3 toimivat.

## Avoimet kysymykset

- Paikalliset mallit vai API: riippuu palvelimen GPU:sta ja muistista.
- Näytetäänkö portaali julkisesti ilman kirjautumista, vai kaikki Accessin takana? Julkinen näkymä ei saa paljastaa agenttien osoitteita tai sisäisiä työkaluja enempää kuin on tarkoitus.
- Kirjautumistapa: sähköpostikoodi riittää yhdelle käyttäjälle; jos farmia näytetään muille, GitHub-kirjautuminen ja ryhmäpohjaiset säännöt.
