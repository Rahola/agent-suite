# Arkkitehtuuripäätökset (ADR)

Jokainen merkittävä päätös kirjataan omaan tiedostoonsa: konteksti, päätös, seuraukset. Päätöstä ei muokata jälkikäteen. Jos se kumotaan, kirjoitetaan uusi ADR, joka viittaa vanhaan.

| # | Päätös | Tila |
|---|---|---|
| [0001](0001-agent-spec-yhteisena-sopimuksena.md) | Agent Spec on factoryn ja test suiten yhteinen sopimus | Hyväksytty |
| [0002](0002-oleta-malli-kompromettoiduksi.md) | Valvonta tehdään mallin ulkopuolella ja testataan olettaen malli kompromettoiduksi | Hyväksytty |
| [0003](0003-monorepo-ja-pakettirajat.md) | Yksi repo, neljä pakettia yksisuuntaisin riippuvuuksin | Hyväksytty |
| [0004](0004-mallit-profiilien-takana.md) | Mallit profiilien takana, kolme pääsytapaa | Hyväksytty |
| [0005](0005-organisaation-policy.md) | Organisaation Policy on oma artefaktinsa ja asettaa kynnysten alarajan | Hyväksytty |
| [0006](0006-kaytostestit-ja-mallien-vertailu.md) | Käytöstestit toistoina, pisteytys deterministisesti, vastaukset tallennettavissa | Hyväksytty |
| [0007](0007-policy-dokumenteista-skillilla.md) | Policy luodaan governance-dokumenteista agentin skillillä, ja lainaukset tarkistetaan koneellisesti | Hyväksytty |
| [0008](0008-kaytostestit-laatuportissa.md) | Käytöstestit kuuluvat laatuporttiin, kun niille on asetettu kynnys | Hyväksytty |
| [0009](0009-suunnitteluagentti-ja-muutosvahti.md) | Suunnitteluagentti on skill, ja oikeuksia laajentava muutos pysäytetään koneellisesti | Hyväksytty |
| [0010](0010-factory-kolmessa-vaiheessa.md) | Factory kolmessa vaiheessa, välissä agenttipaketti ja OCI-image | Hyväksytty |
| [0011](0011-kayttoonotto-ja-mcp-tyokalut.md) | Käyttöönotto kohdesovittimilla, työkalut MCP-palveluina, testit tynkätyökaluilla | Hyväksytty |
| [0012](0012-skillit-agenttineutraaleina.md) | Skillit agenttineutraaleina, oma rekisteri ja asennin | Hyväksytty |
| [0013](0013-pilvikohde-rekisteri-ja-allekirjoitus.md) | Cloud Run -kohde, rekisteri ja portaali, allekirjoitetut julkaisut | Hyväksytty |
| [0014](0014-agenttifarmi-cloudflaren-takana.md) | Agenttifarmi yhdellä palvelimella Cloudflare Tunnelin ja Accessin takana | Hyväksytty |
