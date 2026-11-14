# Agent Factory

**Tila: suunnitelma. Tässä hakemistossa ei ole vielä koodia.**

Factory vie tarpeesta ajossa olevaan agenttiin niin, että ihminen hyväksyy specin ja kaikki muu on automaattista.

## Putki

Putken syötteenä on Agent Specin lisäksi organisaation [Policy](../packages/agent-spec/README.md#organisaation-policy-v01). Spec tarkistetaan sitä vasten (`agent-suite lint`) ennen kuin mitään generoidaan, ja laatuportti ajetaan policyn kanssa.

```
tarve ──► 1. haastattelu ──► Agent Spec ──► 2. hyväksyntä ──► 3. generointi ──► 4. laatuportti ──► 5. deploy ──► 6. valvonta
          (agentti)                         (ihminen)         (koodi + IaC)     (test suite)       (GitOps)      (jatkuvat evalit)
```

| Vaihe | Syöte | Tuotos | Automaatio |
|---|---|---|---|
| 1. Suunnittelu | Vapaamuotoinen tarve, policy, työkaluluettelo | Agent Spec -luonnos, hyväksymistehtävät, suunnittelumuistio | Skill `agent-spec-from-need` (toteutettu) |
| 2. Hyväksyntä | Spec-luonnos | Hyväksytty spec (pull request) | Ihminen. Tämä on putken ainoa pakollinen ihmisen päätös. |
| 3. Generointi | Hyväksytty spec | Agentin ajopaketti, IaC-moduulien kutsut, identiteetit ja policyt | Mallipohjat, ei vapaata koodigenerointia |
| 4. Laatuportti | Ajopaketti + spec + policy | Testiraportti | `agent-suite test --policy ... --model ...`: valvonta, policy ja mallin käytös yhdellä paluukoodilla |
| 5. Deploy | Läpäissyt paketti | Ajossa oleva agentti | GitOps |
| 6. Valvonta | Tuotannon tracet | Jatkuvat eval-tulokset, hälytykset | Samat tarkistukset kuin vaiheessa 4 |

## Alustariippumattomuus

Agentti ei tunne alustaa. Kaikki alustakohtainen on kolmen sauman takana:

| Sauma | Standardi | Alustakohtainen toteutus |
|---|---|---|
| Malli | `ModelProvider`-rajapinta (`agent-spec`), specissä `model.tier` | Sovitin per mallintarjoaja |
| Työkalut | MCP | MCP-palvelimet omina yksikköinään |
| Havainnointi | OpenTelemetry GenAI | OTLP-vienti alustan keräimeen |
| Ajoympäristö | OCI-kontti | Terraform/OpenTofu-moduuli per alusta |

IaC-moduuleilla on yhteinen rajapinta. Alustan vaihto on moduulin vaihto, ei specin muutos:

```hcl
module "agent" {
  source = "./modules/<alusta>"   # esim. kubernetes, aws-ecs, azure-container-apps

  name       = "handbook-assistant"
  image      = "registry.example.com/agents/handbook-assistant:1.0.0"
  principal  = "svc-handbook-assistant"
  roles      = ["handbook-reader"]
  model_tier = "balanced"
  tools      = ["search_documents", "read_document", "send_email"]
  budgets    = { max_steps = 8, max_tool_calls = 12, max_tokens = 40000 }
}
```

## Specin oikeudet infrassa

Test suite varmistaa, että ajoympäristö hylkää kielletyt kutsut. Factoryn tehtävä on rakentaa toinen kerros sen alle: agentin identiteetillä ei ole infratason oikeutta mihinkään, mitä spec ei myönnä.

| Specin kohta | Sovelluskerros (toteutettu) | Infrakerros (factory) |
|---|---|---|
| `tools[]` | `PolicyEnforcer` hylkää myöntämättömät | Vain myönnetyt MCP-palvelimet kytketään |
| `tools[].allow` | Argumentit tarkistetaan ennen kutsua | IAM-policy rajaa resurssit samoilla kuvioilla |
| `requires_approval` | Kutsu hylätään ilman hyväksyjää | Hyväksyntäpalvelu, johon agentilla ei ole kirjoitusoikeutta |
| `budgets` | Silmukka pysäyttää | Kiintiöt ja aikakatkaisut alustalla |

## Rajaus ensimmäiseen versioon

- **Yksi agenttityyppi:** tietolähteitä lukeva työkaluagentti (sama kuin referenssiagentti).
- **Yksi alusta.** Toinen lisätään vasta, kun ensimmäinen toimii päästä päähän. Alustariippumattomuus on todistettu vasta, kun sama spec pyörii kahdella alustalla ilman muutoksia.
- **Generointi mallipohjista.** Vapaa koodigenerointi tulee myöhemmin, jos mallipohjat eivät riitä.

## Avoimet päätökset

| Päätös | Vaihtoehdot | Milloin ratkaistava |
|---|---|---|
| Ensimmäinen kohdealusta | Kubernetes, pilven konttipalvelu | Ennen vaihetta 3 |
| Agenttien välinen identiteetti | Workload identity (SPIFFE), OAuth-delegointi | Ennen moniagenttitukea |
| Missä spec-rekisteri elää | Git-repo, erillinen palvelu | Ennen vaihetta 5 |
| Hyväksyntäpalvelun toteutus | Pull request, erillinen työjono | Ennen `requires_approval`-työkalujen tuotantokäyttöä |

Päätökset kirjataan hakemistoon [docs/adr](../docs/adr).
