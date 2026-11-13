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

- [ ] Ensimmäinen `ModelProvider`-sovitin oikealle LLM:lle
- [ ] Toinen sovitin eri tarjoajalle. Vasta tämä todistaa, että mallisauma pitää.
- [ ] Tracen vienti OpenTelemetryyn (OTLP)
- [ ] Käytöstestien ajotapa: toistot, tilastollinen läpäisyehto, kustannusraja per ajo
- [ ] Hyväksyjän toteutus `requires_approval`-työkaluille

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

- [ ] Spec → ajopaketti mallipohjasta (kontti)
- [ ] IaC-moduuli ensimmäiselle alustalle
- [ ] Laatuportti putkessa: deploy vain läpäisseelle
- [ ] Tarve → spec -haastatteluagentti
- [ ] IaC-moduuli toiselle alustalle
- [ ] Jatkuvat evalit tuotannon traceista

## Vaihe 4: hallinta ja moniagenttisuus

- [ ] Agenttirekisteri: omistaja, versio, tila, viimeisin testitulos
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
