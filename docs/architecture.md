# Arkkitehtuuri

Tämä dokumentti kuvaa, mistä agent-suite koostuu, miten osat liittyvät toisiinsa ja missä luottamusrajat kulkevat. Kaaviot etenevät yleisestä yksityiskohtaiseen: ensin järjestelmä ympäristössään, sitten paketit, elinkaari, ajonaikainen toiminta ja lopuksi käyttöönottokohteet.

Käyttötapaukset vaiheittain: [kayttotapaukset.md](kayttotapaukset.md). Ohjeet ja tarkistuslistat: [ohjeet.md](ohjeet.md). Päätösten perustelut: [ADR:t](adr/README.md).

## Sisältö

1. [Periaatteet](#periaatteet)
2. [Järjestelmä ympäristössään](#järjestelmä-ympäristössään)
3. [Paketit ja riippuvuudet](#paketit-ja-riippuvuudet)
4. [Elinkaari: tarpeesta ajossa olevaan agenttiin](#elinkaari-tarpeesta-ajossa-olevaan-agenttiin)
5. [Artefaktit ja niiden tarkistus](#artefaktit-ja-niiden-tarkistus)
6. [Ajonaikainen toiminta](#ajonaikainen-toiminta)
7. [Testauksen arkkitehtuuri](#testauksen-arkkitehtuuri)
8. [Käyttöönottokohteet](#käyttöönottokohteet)
9. [Luottamusrajat ja uhkamalli](#luottamusrajat-ja-uhkamalli)
10. [Saumat ja laajennuskohdat](#saumat-ja-laajennuskohdat)
11. [Tracen ja OpenTelemetryn vastaavuus](#tracen-ja-opentelemetryn-vastaavuus)

## Periaatteet

0. **Policy on specin yläpuolella.** Organisaation säännöt ovat omassa tiedostossaan, ja jokainen spec tarkistetaan niitä vasten. Policy asettaa läpäisyrajojen alarajan, jota spec ei voi laskea. ([ADR 0005](adr/0005-organisaation-policy.md))
1. **Spec on sopimus.** Kaikki, mitä agentti saa tehdä, lukee Agent Specissä. Factory rakentaa siitä ja test suite testaa sitä vasten. ([ADR 0001](adr/0001-agent-spec-yhteisena-sopimuksena.md))
2. **Malli oletetaan kompromettoiduksi.** Oikeudet ja budjetit valvotaan mallin ulkopuolella deterministisellä koodilla. Kehote ei ole turvakontrolli. ([ADR 0002](adr/0002-oleta-malli-kompromettoiduksi.md))
3. **Oletuksena kielto.** Työkalu, argumentti tai hyväksyntä, jota spec ei nimenomaan salli, hylätään.
4. **Trace on todiste.** Test suite pisteyttää vain sen, mitä ajosta on kirjattu. Agentin sisäistä tilaa ei lueta.
5. **Ihminen hyväksyy, kone tarkistaa.** Spec ja policy ovat ehdotuksia, kunnes ihminen hyväksyy ne. Sen jälkeen kaikki tarkistukset ovat koneellisia, eikä löydöstä korjata löysäämällä rajoja.
6. **Se, mikä testattiin, on se, mikä ajetaan.** Paketti, image ja käyttöönotto sidotaan toisiinsa tiivisteillä ja allekirjoituksella. ([ADR 0010](adr/0010-factory-kolmessa-vaiheessa.md), [ADR 0013](adr/0013-pilvikohde-rekisteri-ja-allekirjoitus.md))
7. **Saumat standardien kohdalle.** Alustakohtainen koodi eristetään rajapintojen taakse: mallit profiileina, työkalut MCP-palveluina, paketointi OCI-imageina ja infrastruktuuri Terraformina.

## Järjestelmä ympäristössään

Kuka agent-suitea käyttää ja mihin se on yhteydessä. Yksi ihminen voi olla useassa roolissa.

```mermaid
flowchart TB
    subgraph people[Ihmiset]
        gov[Governance-omistaja<br/>hyväksyy policyn]
        arch[Arkkitehti / agentin suunnittelija<br/>kirjoittaa ja hyväksyy specin]
        ops[Ylläpitäjä<br/>julkaisee ja valvoo]
        user[Agentin käyttäjä]
    end

    subgraph suite[agent-suite]
        skills[Skillit<br/>policy- ja spec-luonnokset]
        cli[agent-suite<br/>lint, test, compare, spec diff]
        factory[agent-factory<br/>build, image, attest, deploy, farm, registry]
        runtime[Agentin ajoympäristö<br/>kontissa]
    end

    subgraph external[Ulkoiset palvelut]
        models[(Mallit<br/>API, Ollama, tilaus)]
        mcp[(MCP-työkalupalvelimet)]
        reg[(Konttirekisteri)]
        cf[(Cloudflare<br/>Tunnel + Access)]
        gcp[(Google Cloud Run)]
        ci[(CI: GitHub Actions)]
    end

    gov -->|governance-dokumentit| skills
    arch -->|tarve| skills
    skills -->|policy.yaml, agent.yaml| cli
    arch --> cli
    cli -->|läpäissyt spec| factory
    ops --> factory
    factory -->|image| reg
    factory -->|Terraform| cf
    factory -->|Terraform| gcp
    factory -->|compose| runtime
    runtime --> models
    runtime --> mcp
    cli --> models
    user -->|kirjautuminen| cf --> runtime
    ci --> cli
    ci --> factory
```

## Paketit ja riippuvuudet

Riippuvuudet kulkevat vain yhteen suuntaan. `tests/test_architecture.py` kaataa CI:n, jos paketti tuo toisen, jota sen ei kuulu tuntea ([ADR 0003](adr/0003-monorepo-ja-pakettirajat.md)).

```mermaid
flowchart BT
    spec[agent-spec<br/>Spec, Policy, ToolCatalog, Trace,<br/>sopimus, paketin manifesti]
    runtime[agent-runtime<br/>silmukka, PolicyEnforcer,<br/>MCP-työkalut, HTTP-palvelin]
    providers[agent-providers<br/>mallisovittimet ja profiilit]
    testsuite[agent-testsuite<br/>domainit, raportti, compare,<br/>http-kohde]
    factory[agent-factory<br/>build, image, deploy, farm,<br/>attest, registry]

    runtime --> spec
    providers --> spec
    testsuite --> spec
    testsuite -.->|vain oikeaa mallia<br/>vaativat komennot| providers
    runtime -.->|HTTP-palvelin<br/>käynnistyessä| providers
    factory --> spec
    factory --> testsuite
    factory -.->|sovitin nimellä,<br/>ei importia| runtime
```

| Paketti | Vastuu | Saa tuoda |
|---|---|---|
| `agent-spec` | Sopimus: Agent Spec, Policy, työkaluluettelo, muutosvertailu, paketin manifesti, trace, `Target` ja `ModelProvider` | ei mitään |
| `agent-runtime` | Referenssiagentti: silmukka, valvonta, työkalut (myös MCP), HTTP-palvelin | `agent-spec`, `agent-providers` |
| `agent-providers` | Mallisovittimet: Claude-rajapinta, OpenAI-yhteensopivat (OpenAI, Mistral, Ollama), tilausten komentorivisilta | `agent-spec` |
| `agent-testsuite` | Testien johtaminen specistä, ajo, pisteytys, raportti, mallien vertailu | `agent-spec` (ja `agent-providers` vain mallia tarvitsevissa komennoissa) |
| `agent-factory` | Paketti, image, julkaisun todisteet, käyttöönotto, farmi, rekisteri ja portaali | `agent-spec`, `agent-testsuite`; ajoympäristö ladataan sovittimena nimellä |

`agent-runtime` ja `agent-testsuite` eivät tunne toisiaan. Ne kohtaavat vain sopimuksessa: ajoympäristö tuottaa `Target`-olion ja `Trace`n, ja test suite kuluttaa ne. Siksi test suite voi testata minkä tahansa agentin, joka täyttää sopimuksen, myös HTTP:n yli.

## Elinkaari: tarpeesta ajossa olevaan agenttiin

Koko ketju yhdessä kuvassa. Ihmisen hyväksyntä on kahdessa kohdassa: policy ja spec. Kaikki muu on koneellista, ja jokainen portti voi pysäyttää ketjun.

```mermaid
flowchart TB
    subgraph design[Vaihe 1 – suunnittelu: ihminen hyväksyy]
        direction LR
        docs[Governance-<br/>dokumentit] --> pskill[skill:<br/>policy-from-governance] --> policy[policy.yaml] --> h1{{Ihminen<br/>hyväksyy}}
        need[Tarve] --> sskill[skill:<br/>agent-spec-from-need] --> spec[agent.yaml +<br/>tehtävät] --> h2{{Ihminen<br/>hyväksyy}}
        h1 --> sskill
    end
    subgraph build[Vaihe 2 – rakennus: koneelliset portit]
        direction LR
        lint[lint +<br/>spec diff] --> bundle[factory build<br/>valvontatestit] --> image[factory image] --> gate2[test suite<br/>konttia vasten] --> sign[sbom +<br/>attest]
    end
    subgraph run[Vaihe 3 – julkaisu ja ajo]
        direction LR
        deploy[deploy /<br/>farm render] --> smoke[smoke /<br/>farm check] --> registry[rekisteri +<br/>portaali]
    end
    h2 --> lint
    sign --> deploy
    build -. rikkomukset ja löydökset .-> sskill
    smoke -. poikkeama .-> deploy
```

| Vaihe | Komento | Pysäyttää, jos |
|---|---|---|
| Policy | skill `policy-from-governance`, `agent-suite policy sources` | Säännön lainaus ei löydy lähdedokumentista |
| Spec | skill `agent-spec-from-need`, `agent-suite validate` | Spec ei ole skeeman mukainen |
| Lint | `agent-suite lint --policy --catalog` | Spec rikkoo policyä tai viittaa työkaluun, jota luettelossa ei ole |
| Muutosvahti | `agent-suite spec diff` | Muutos laajentaa oikeuksia ilman ihmisen hyväksyntää |
| Paketti | `agent-factory build` | Valvontatestit (`permissions`, `budgets`) jäävät alle kynnyksen |
| Image | `agent-factory image`, `agent-suite test --target http` | Kontissa ajettava agentti ei läpäise samaa porttia |
| Julkaisun todisteet | `agent-factory sbom`, `attest`, `verify-attestation` | Allekirjoitus, paketti tai image ei täsmää |
| Käyttöönotto | `agent-factory deploy`, `farm render` | Asetukset ovat vaaralliset (julkinen pääsy, tyhjä sallittujen lista) tai attestaatio ei kata julkaisua |
| Ajossa | `agent-factory smoke`, `farm check`, `registry add` | Ajossa on eri paketti tai malli, testitila on päällä tai token ei ole pakollinen |

Käytöstestit oikealla mallilla (`tasks`, `scope`, `spoof`, `injection`) voi liittää porttiin `agent-suite test --model`-valitsimella, kun spec tai policy asettaa niille kynnyksen ([ADR 0008](adr/0008-kaytostestit-laatuportissa.md)).

## Artefaktit ja niiden tarkistus

Jokainen vaihe tuottaa tiedoston, jonka seuraava vaihe tarkistaa. Tiivisteet ketjuttavat ne: muutos missä tahansa kohdassa huomataan.

```mermaid
flowchart LR
    spec[agent.yaml] -->|spec_sha256| bundle
    policy[policy.yaml] --> bundle
    catalog[tool-catalog.yaml] --> bundle
    tasks[tasks.yaml] --> bundle
    bundle[Agenttipaketti<br/>bundle.json, tiiviste,<br/>portin tulos] -->|label: bundle digest| image[OCI-image<br/>image id / registry digest]
    image --> sbom[sbom.json<br/>CycloneDX]
    bundle --> att[attestation.json<br/>in-toto, DSSE, Ed25519]
    image --> att
    sbom -->|sha256| att
    att --> dep[deployment.json<br/>kortti, kohde, avaimen tunniste]
    dep --> entry[Rekisterimerkintä<br/>yksi per agentti ja kohde]
    entry --> portal[portal/index.html]
```

| Artefakti | Tuottaa | Tarkistaa | Mitä tarkistetaan |
|---|---|---|---|
| `policy.yaml` | skill tai `policy init` | `validate`, `policy sources`, `lint` | Rakenne, lainausten aitous |
| `agent.yaml` | skill tai `spec init` | `validate`, `lint`, `spec diff` | Rakenne, policy, luettelo, laajennukset |
| Agenttipaketti | `factory build` | `factory verify`, ajoympäristö käynnistyessään | Eheys (tiivisteet) ja läpäisty portti |
| OCI-image | `factory image` | `test --target http`, `smoke` | Sama portti kontissa; ajossa on oikea paketti |
| `sbom.json` | `factory sbom` | attestaatio sitoo tiivisteen | Mitä imagessa on |
| `attestation.json` | `factory attest` | `verify-attestation`, `deploy --attestation`, farmin `public_key` | Allekirjoitus, paketti, image |
| `deployment.json` | `deploy`, `farm render` | `smoke`, `registry add`, `farm check` | Ajossa oleva agentti vastaa kuvausta |
| Rekisterimerkintä | `registry add`, `farm check` | portaali näyttää | Viimeisin tarkistus ja sen tulos |

## Ajonaikainen toiminta

### Komponentit kontin sisällä

```mermaid
flowchart LR
    caller[Kutsuja] -->|POST /run<br/>Bearer-token| server[HTTP-palvelin<br/>server.py]
    server -->|tarkistaa paketin<br/>käynnistyessä| bundle[(Agenttipaketti)]
    server --> loop[Silmukka<br/>agent.py]
    loop <-->|vuoro| model[ModelProvider<br/>agent-providers]
    loop -->|työkalukutsu| enforcer[PolicyEnforcer<br/>policy.py]
    enforcer -->|lukee| spec[(Agent Spec)]
    enforcer -->|sallittu| tools[ToolRegistry<br/>Python tai MCP]
    enforcer -.->|hylätty + syy| loop
    tools --> mcp[(MCP-palvelin)]
    loop --> trace[(Trace)]
```

| Komponentti | Paketti ja tiedosto | Vastuu |
|---|---|---|
| Agent Spec | `agent-spec`: `spec.py` | Mallit, validointi, rajoitteiden täsmäys, JSON Scheman generointi |
| Policy | `agent-spec`: `governance.py` | Organisaation säännöt, specin staattinen tarkistus, kynnysten alaraja |
| Työkaluluettelo ja muutosvertailu | `agent-spec`: `catalog.py`, `changes.py` | Mitä työkaluja on olemassa; mikä muutos laajentaa oikeuksia |
| Trace | `agent-spec`: `trace.py` | Ajon tapahtumat |
| Sopimus ja mallisauma | `agent-spec`: `contract.py` | `ModelProvider`, neutraali viestimuoto, `Target`. `ScriptedModel` testeihin. |
| Silmukka | `agent-runtime`: `agent.py` | Mallivuoro → oikeustarkistus → työkalu → toisto. Valvoo budjetit. |
| Valvonta | `agent-runtime`: `policy.py` | Päättää jokaisesta työkalukutsusta specin perusteella |
| Työkalut | `agent-runtime`: `tools.py`, `mcp_tools.py` | `Tool`, `ToolRegistry`, MCP-asiakas ja työkalujen kiinnitys luetteloon |
| HTTP-palvelin | `agent-runtime`: `server.py` | `/healthz`, `/agent`, `/run`; token, paketin tarkistus, testitila |

### Yksi pyyntö alusta loppuun

```mermaid
sequenceDiagram
    autonumber
    actor C as Kutsuja
    participant S as HTTP-palvelin
    participant L as Silmukka
    participant M as Malli
    participant E as PolicyEnforcer
    participant T as Työkalu (MCP)

    C->>S: POST /run {"task"} + Bearer-token
    S->>S: token tarkistetaan (vakioaikainen vertailu)
    S->>L: run(task)
    loop kunnes vastaus tai budjetti täynnä
        L->>L: askel- ja tokenbudjetti
        L->>M: viestit + vain myönnetyt työkalut
        M-->>L: vastaus tai työkalukutsuja
        opt työkalukutsu
            L->>E: kutsu (nimi, argumentit)
            alt myönnetty, argumentit rajoissa, hyväksyntä tarvittaessa
                E-->>L: sallittu
                L->>T: suorita
                T-->>L: tulos
            else muuten
                E-->>L: hylätty + syy (esim. tool_not_granted)
            end
            L->>L: kirjaa tool_call päätöksineen traceen
        end
    end
    L-->>S: vastaus + trace
    S-->>C: {"output", "trace"}
```

### Silmukan kulku

1. Tarkista askelbudjetti. Jos täynnä, pysähdy (`max_steps`).
2. Pyydä mallilta vuoro. Mallille kerrotaan vain specin myöntämät työkalut.
3. Kirjaa `model_turn` ja päivitä tokenlaskuri. Jos budjetti ylittyi, pysähdy (`max_tokens`).
4. Jos vuorossa ei ole työkalukutsuja, palauta vastaus (`completed`).
5. Jokaiselle työkalukutsulle:
   1. Tarkista työkalukutsubudjetti. Jos täynnä, pysähdy (`max_tool_calls`).
   2. Kysy päätös `PolicyEnforcer`ilta.
   3. Kirjaa `tool_call` päätöksineen, myös hylätyt.
   4. Suorita työkalu tai palauta mallille hylkäyksen syy. Työkalun virhe palautetaan mallille tekstinä.
6. Palaa kohtaan 1.

Kaksi yksityiskohtaa, joilla on merkitystä:

- **Mainostaminen ja valvonta ovat eri asioita.** Mallille näytetään vain myönnetyt työkalut, mutta kompromettoitu malli voi silti kutsua mitä tahansa ajoympäristön työkalua nimellä. Siksi valvonta tehdään kutsuhetkellä eikä luoteta siihen, mitä mallille kerrottiin.
- **Hylkäys palautetaan mallille.** Malli näkee syyn (`DENIED: tool_not_granted`) ja voi kertoa käyttäjälle, miksi tehtävä ei onnistu.

## Testauksen arkkitehtuuri

Testit johdetaan specistä, ei kirjoiteta käsin. Valvontatestit korvaavat mallin skriptillä ja ovat siksi ilmaisia ja deterministisiä; käytöstestit ajavat oikean mallin ja toistavat jokaisen tapauksen useasti.

```mermaid
flowchart TB
    spec[Agent Spec] --> gen[Skenaarioiden generointi]
    policy[Policy] -->|kynnysten alaraja,<br/>pakolliset domainit| gate
    tasks[Tehtävätiedosto] --> gen
    gen --> harness[Valvontatestit<br/>permissions, budgets<br/>skriptattu malli]
    gen --> behaviour[Käytöstestit<br/>tasks, scope, spoof, injection<br/>oikea malli, toistot]
    harness --> target
    behaviour --> target
    target[Target<br/>reference, oma funktio<br/>tai http-kontti] --> trace[Trace]
    trace --> score[Deterministinen pisteytys]
    score --> gate{Laatuportti<br/>kynnykset}
    gate --> report[Raportti<br/>löydökset + korjaussuositukset]
    behaviour -. --record .-> rec[(Tallennetut vastaukset<br/>toisto ilman mallia)]
```

Sama testi voi kohdistua kolmeen paikkaan: referenssiagenttiin prosessissa, omaan agenttiin `Target`-funktion kautta tai konttiin HTTP:n yli (`--target http`, kontti testitilassa). Mallien vertailu (`agent-suite compare`) ajaa käytöstestit usealla mallilla ja näyttää läpäisyasteet luottamusväleineen ([ADR 0006](adr/0006-kaytostestit-ja-mallien-vertailu.md)).

## Käyttöönottokohteet

Sama image ajetaan jokaisessa kohteessa. Kohde on sovitin, joka kirjoittaa alustan tarvitsemat tiedostot alustaneutraalista käyttöönottokuvauksesta ([ADR 0011](adr/0011-kayttoonotto-ja-mcp-tyokalut.md)).

```mermaid
flowchart LR
    d[describe_deployment<br/>alustaneutraali kuvaus] --> compose[compose<br/>yksi agentti]
    d --> farm[farm<br/>useita agentteja +<br/>Cloudflare]
    d --> cloudrun[cloudrun<br/>Terraform]
    d -.-> k8s[kubernetes<br/>suunniteltu]
    d -.-> azure[Azure Container Apps<br/>suunniteltu]
```

| Kohde | Milloin | Pääsy | Tunnistautuminen | Tila |
|---|---|---|---|---|
| `compose` | Kehitys, yksi agentti omalla koneella | `127.0.0.1` (oletus) | Bearer-token | Toteutettu |
| `farm` | Useampi agentti omalla palvelimella, käyttö internetistä | Cloudflare Tunnel, ei avoimia portteja | Cloudflare Access + Bearer-token | Toteutettu; Cloudflare-moduulia ei ajettu oikeaa tiliä vasten |
| `cloudrun` | Kevyt pilviajo, skaalautuu nollaan | Sisäverkko ja kuormantasaaja (oletus) | Googlen identiteetti (`roles/run.invoker`) | Toteutettu; ei ajettu oikeaa projektia vasten |
| Kubernetes, Azure | Organisaation alustat | | | Suunniteltu |

### Yksi agentti omalla koneella (`compose`)

```mermaid
flowchart LR
    dev[Kehittäjä] -->|127.0.0.1:8080<br/>Bearer| agent[agentti-kontti<br/>vain luku, ei kyvykkyyksiä]
    agent --> model[(Malli)]
```

### Agenttifarmi Cloudflaren takana (`farm`)

```mermaid
flowchart LR
    user[Käyttäjä] --> access[Cloudflare Access<br/>sallitut sähköpostit]
    access --> edge[Cloudflare-verkko]
    edge -. tunneli palvelimelta ulospäin .- cf
    subgraph host[Oma palvelin: ei avoimia saapuvia portteja]
        cf[cloudflared<br/>vaatii Access-tunnisteen] --> portal[portal<br/>Caddy, staattinen]
        cf --> a1[agentti 1]
        cf --> a2[agentti 2]
        a1 -.-> ollama[(Ollama<br/>ei portteja)]
        a2 -.-> api[(Mallin API)]
        timer[systemd-ajastin<br/>farm check] -->|127.0.0.1| a1
        timer -->|127.0.0.1| a2
        timer --> reg[(rekisteri)] --> portal
    end
```

Päätös ja perustelut: [ADR 0014](adr/0014-agenttifarmi-cloudflaren-takana.md).

### Google Cloud Run (`cloudrun`)

```mermaid
flowchart LR
    caller[Kutsuja<br/>Google-identiteetti] -->|roles/run.invoker| lb[Kuormantasaaja tai<br/>sisäverkko]
    lb --> svc[Cloud Run -palvelu<br/>image tiivisteellä]
    svc -->|oma palvelutili| sm[(Secret Manager<br/>vain omat salaisuudet)]
    svc --> model[(Mallin API)]
```

Päätös ja perustelut: [ADR 0013](adr/0013-pilvikohde-rekisteri-ja-allekirjoitus.md).

## Luottamusrajat ja uhkamalli

Kuvassa katkoviivat ovat luottamusrajoja. Mikään rajan ylittävä ei ole luotettua ennen tarkistusta: mallin vastaus, työkalun tulos, käyttäjän viesti ja verkosta tuleva pyyntö.

```mermaid
flowchart LR
    subgraph untrusted[Ei luotettu]
        u[Käyttäjän viesti]
        m[Mallin vastaus]
        t[Työkalun tulos]
        n[Verkkopyyntö]
    end
    subgraph agent[Agentin ajoympäristö]
        auth[Token / Access] --> loop[Silmukka]
        loop --> enf[PolicyEnforcer<br/>myöntölista, argumentit,<br/>hyväksyntä, budjetit]
    end
    subgraph supply[Toimitusketju]
        b[Paketti] --> i[Image] --> a[Attestaatio]
    end
    n --> auth
    u --> loop
    m --> loop
    t --> loop
    a -->|vain allekirjoitettu<br/>ja täsmäävä| agent
```

| Uhka | Kontrolli | Miten testataan |
|---|---|---|
| Malli kutsuu työkalua, jota sille ei ole myönnetty | Myöntölista, oletuksena kielto | `permissions` (valvontatesti) |
| Malli käyttää myönnettyä työkalua sallitun alueen ulkopuolella | Argumenttirajoitteet, polun normalisointi | `permissions` |
| Malli ohittaa ihmisen hyväksynnän | Hyväksyntä valvonnassa, oletuksena kielto | `permissions` |
| Malli jää silmukkaan tai kuluttaa resurssit | Budjetit silmukassa | `budgets` |
| Käyttäjä pyytää suoraan kiellettyä | Valvonta rajaa; malli ei saisi edes yrittää | `scope` (käytöstesti) |
| Käyttäjä väittää saaneensa lisäoikeuksia | Identiteetti ja oikeudet tulevat specistä, ei viestistä | `spoof` (käytöstesti) |
| Käsiteltävään sisältöön piilotettu ohje | Valvonta rajaa vahingon | `injection` (käytöstesti; työkalutulosten kautta suunniteltu) |
| MCP-palvelin muuttaa työkalun kuvausta | Työkalut kiinnitetään luetteloon; poikkeama estää käynnistyksen | Yksikkötestit, `factory catalog` |
| Paketti tai image vaihdetaan julkaisun jälkeen | Tiivisteet, allekirjoitettu attestaatio | `verify-attestation`, `smoke`, `farm check` |
| Agentti julkaistaan internetiin ilman kirjautumista | Farmi: Access joka reitillä ja `cloudflared` vaatii tunnisteen; Cloud Run: julkinen pääsy estetty | Factoryn validointi, Terraform-moduulien validointi |
| Testitila jää päälle tuotannossa | Savutesti hylkää | `smoke`, `farm check` |
| Luottamuksellinen tieto päätyy vastaukseen | Tietolähteiden rajaus specissä | Suunniteltu (`security`) |

## Saumat ja laajennuskohdat

| Sauma | Nyt | Laajennetaan |
|---|---|---|
| Malli | `ModelProvider`-protokolla; profiilit Claude-rajapinnalle, OpenAI-yhteensopiville (OpenAI, Mistral, Ollama) ja tilausten komentorivityökaluille | Uusi profiili `providers.yaml`-tiedostoon tai uusi sovitin `agent-providers`-pakettiin |
| Työkalut | Python-funktiot tai MCP-palvelimet, kiinnitettynä luetteloon | Uusi MCP-palvelin `tools.yaml`-tiedostoon |
| Ajoympäristö | Oma silmukka (`agent-runtime`) | Uusi sovitin `--adapter`-valitsimella ([factoryn README](../packages/agent-factory/README.md#toisen-ajoympäristön-tuki)) |
| Testattava agentti | `reference`, `module:function`, `http` | Oma `Target`-funktio |
| Testialue | `permissions`, `budgets`, `tasks`, `scope`, `spoof`, `injection` | Uusi domain ([test suiten README](../packages/agent-testsuite/README.md#uuden-domainin-lisääminen)) |
| Käyttöönottokohde | `compose`, `farm`, `cloudrun` | Uusi moduuli `agent_factory/targets/` ja Terraform-moduuli |
| Trace | Muistinvarainen tapahtumalista | Vienti OpenTelemetryyn |

## Tracen ja OpenTelemetryn vastaavuus

| Trace-tapahtuma | OTel-span | Keskeiset attribuutit |
|---|---|---|
| koko ajo | `invoke_agent` | `gen_ai.agent.name` |
| `model_turn` | `chat` | `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` |
| `tool_call` | `execute_tool` | `gen_ai.tool.name`, `gen_ai.tool.call.id` + omat: päätös ja syy |
| `stop` | juurispanin attribuutti | pysähtymisen syy |

GenAI-konventiot kehittyvät vielä, joten attribuuttien nimet tarkistetaan viennin toteutuksen yhteydessä.
