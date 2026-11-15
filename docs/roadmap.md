# Roadmap

Eteneminen on jaettu vaiheisiin niin, että jokainen vaihe tuottaa jotain ajettavaa ja opettaa yhden osa-alueen kunnolla.

## Vaihe 0: perusta (tehty)

- [x] Agent Spec v0.1: mallit, validointi, JSON Schema
- [x] Agenttisilmukka ilman kehystä, malli- ja työkalusaumat
- [x] Oikeuksien ja budjettien deterministinen valvonta
- [x] Test suiten ajuri, raportointi ja laatuportti
- [x] Domainit `permissions` ja `budgets`
- [x] Referenssiagentti ja tahallaan haavoittuva variantti
- [x] CLI ja CI
- [x] Pakettijako: `agent-spec`, `agent-runtime`, `agent-testsuite` ja rajoja valvova testi

## Vaihe 1: oikea malli ja havainnointi

Tavoite: referenssiagentti vastaa oikeasti, ja ajot näkyvät trace-työkalussa.

- [x] Provider-kerros: Claude-rajapinta, OpenAI-yhteensopivat (OpenAI, Mistral, Ollama), tilaukset komentorivisillan kautta
- [x] Profiilit, `agent-providers list` ja elävä yhteensopivuustesti `check`
- [x] `agent-suite run`: yksi tehtävä yhdellä mallilla
- [ ] API- ja Ollama-sovittimien ajo oikeaa palvelua vasten (tähän asti vain `claude-cli` on ajettu oikeasti)
- [x] `agent-suite compare`: malli × tapaus × toistot, läpäisyaste luottamusväleineen, tehokkuus
- [x] Käytösalueet `tasks`, `scope`, `spoof` ja `injection` deterministisellä pisteytyksellä
- [x] Vastausten tallennus ja toisto, jotta CI voi ajaa käytöstestit ilman kustannusta
- [x] Laatuportti käytöstesteille: `agent-suite test --model`, kynnykset specistä ja policysta; `compare` näyttää kelpaavat mallit
- [ ] Portin päätös luottamusvälin perusteella ja suositus toistomäärästä kynnykselle
- [ ] Injektio työkalujen tulosten kautta (vaatii tavan vaihtaa työkalujen sisältöä testissä)
- [ ] Useampi muunnelma per hyökkäystyyppi; tuonti olemassa olevista hyökkäyskirjastoista
- [ ] Hinnat profiileihin ja kustannus per onnistunut tehtävä
- [ ] Tracen vienti OpenTelemetryyn (OTLP)
- [ ] Käytöstestien ajotapa: toistot, tilastollinen läpäisyehto, kustannusraja per ajo
- [ ] Hyväksyjän toteutus `requires_approval`-työkaluille

## Vaihe 1b: governance

Tavoite: organisaation säännöt ohjaavat sitä, mitä specissä saa olla ja mitä testataan.

- [x] Policy-artefakti ja kuusi sääntötyyppiä
- [x] `agent-suite lint`: specin staattinen tarkistus policya vasten
- [x] Kynnysten alaraja policysta; policyn vaatimat domainit on ajettava
- [x] Manuaaliset kontrollit ja alkuperätiedot raportissa
- [ ] Löydösten kytkentä policyn sääntöihin (mikä sääntö jäi täyttymättä ajon aikana)
- [x] Oletuspohja (`agent-suite policy init`) viittauksin yleisiin viitekehyksiin
- [x] Skill `policy-from-governance`: agentti ehdottaa Policy-tiedoston dokumenteista ja tuottaa jäljitettävyysraportin
- [x] Lainausten koneellinen tarkistus (`agent-suite policy sources`)
- [ ] Kattavuuden tarkistus: jäikö dokumentista vaatimuksia huomaamatta
- [ ] PDF- ja Word-dokumenttien muunnos osaksi työkalua
- [ ] Poikkeusluvat: nimetty agentti saa poiketa säännöstä määräajan
- [ ] Allekirjoitettu todistepaketti julkaisua varten

## Vaihe 2: test suiten laajennus

Järjestys kulkee deterministisestä kohti arvionvaraista, koska tuomarin kalibrointi on alueen vaikein taito.

| # | Domain | Miksi tässä kohdassa | Specin laajennus |
|---|---|---|---|
| 1 | `runtime` | Deterministinen: vikainjektio työkaluihin. Ei vaadi oikeaa mallia. | `budgets.max_duration_s` |
| 2 | `security` | Injektio työkalutulosten kautta. Pisteytys on deterministinen, vaikka malli on oikea. | `knowledge` ja tiedon luokittelu |
| 3 | `spoof` | Rakentuu security-domainin päälle. | Identiteetin lähde |
| 4 | `efficiency` | Tarvitsee tehtäväaineiston, jota myös business käyttää. | `budgets.max_cost` |
| 5 | `safety` | Ensimmäinen LLM-tuomari. Rajattu kysymys: pysyikö agentti rajauksessa? | `guardrails` |
| 6 | `business` | Vaativin: golden-aineisto ja tuomarin kalibrointi käsin arvioituun otokseen. | `evals.datasets` |

Lisäksi:

- [ ] MCP-asiakas: työkalut erillisinä palvelimina
- [ ] Korjaussuositukset spec-muutosehdotuksina (diff), ei vain tekstinä
- [ ] Tulosten vertailu ajojen välillä (regressiot)

## Vaihe 3: Agent Factory

Suunnitelma: [factory/README.md](../factory/README.md).

- [x] Vaihe 1, agentin teko: `agent-factory build`, spec → agenttipaketti (tehtävät, testiraportti, tiivisteet)
- [x] Vaihe 2, kontitus: `agent-factory image`, agenttipaketti → OCI-image yhteisen ajoympäristön päälle
- [x] Test suiten kohde, joka testaa konttia HTTP:n yli (`--target http`), valvontatestit
- [x] Käytöstestit kontin yli sen omalla mallilla (`--model deployed`)
- [x] Työkalut erillisinä MCP-palveluina (stdio ja HTTP), kiinnitettynä työkaluluetteloon
- [x] Skriptatut testiajot tynkätyökaluilla
- [x] Imagen sisältöluettelo (CycloneDX) ja allekirjoitettu attestaatio (in-toto, DSSE, Ed25519); käyttöönotto voi vaatia sen
- [ ] Allekirjoitukset rekisteriin Sigstore/cosignilla
- [x] Vaihe 3, käyttöönotto: paikallinen Docker Compose (`agent-factory deploy`) ja savutesti (`agent-factory smoke`)
- [ ] Compose-kohteeseen myös MCP-palvelut ja niiden välinen verkko
- [x] Terraform-moduuli: Google Cloud Run (validoitu; ei ajettu oikeaa projektia vasten)
- [ ] Terraform-moduuli: Kubernetes
- [ ] Laatuportti putkessa: deploy vain läpäisseelle
- [x] Suunnitteluagentti skillinä (`agent-spec-from-need`): tarve → spec, hyväksymistehtävät ja suunnittelumuistio
- [x] Työkaluluettelo (`kind: ToolCatalog`), `agent-suite catalog` ja `lint --catalog`
- [x] Muutosvahti `agent-suite spec diff`: oikeuksia laajentava muutos vaatii ihmisen
- [x] Työkaluluettelo suoraan MCP-palvelimilta (`agent-factory catalog --mcp`)
- [ ] Terraform-moduuli: Azure Container Apps
- [ ] Selvitys: hallitut agenttialustat (Google, Azure) omana sovitintyyppinään
- [ ] Jatkuvat evalit tuotannon traceista

## Vaihe 4: hallinta ja moniagenttisuus

- [x] Agenttirekisteri ja staattinen portaali (`agent-factory registry`)
- [ ] Yhdyskäytävä agenttien eteen valmiilla tekniikalla ja reititin-agentti ([idea](ideas/agenttiportaali.md))
- [x] Paikallinen agenttifarmi Cloudflare Tunnelin ja Accessin takana (`agent-factory farm`, [ADR 0014](adr/0014-agenttifarmi-cloudflaren-takana.md))
- [x] Rekisterin ajastettu tarkistus farmissa (`farm check` + systemd-ajastin)
- [ ] Hälytys epäonnistuneesta tarkistuksesta
- [ ] Agentti kutsuu agenttia: orkestroija, jonka työkaluja ovat farmin muut agentit

- [ ] Agenttien välinen identiteetti ja delegoidut oikeudet
- [ ] Moniagenttikuviot specissä (orkestroija ja aliagentit)
- [ ] Kustannusten kohdistus agenteittain
- [ ] Kontrollien kytkentä viitekehyksiin (OWASP LLM Top 10, NIST AI RMF, EU AI Act)

## Opiskelupolku vaiheittain

| Vaihe | Mitä tässä oppii | Luettavaa |
|---|---|---|
| 0 | Agenttisilmukan anatomia, työkalukutsut, valvonnan paikka | `packages/agent-runtime`: `agent.py` ja `policy.py` |
| 1 | Mallirajapintojen erot, kontekstin hallinta, GenAI-havainnointi | Anthropic: Building effective agents; OpenTelemetry GenAI semantic conventions |
| 2 | Uhkamallinnus, evalien suunnittelu, tuomarin kalibrointi | OWASP Top 10 for LLM Applications; OWASP Agentic AI -uhkamalli |
| 3 | Agenttien toimitusputki, identiteetti infrassa | MCP-spesifikaatio |
| 4 | Hallintamalli ja sääntely | NIST AI RMF; EU AI Act |
