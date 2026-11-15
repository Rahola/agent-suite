# agent-runtime

Referenssitoteutus agentin ajoympäristöstä: käsin kirjoitettu agenttisilmukka ilman kehystä, specin deterministinen valvonta ja työkalurekisteri.

Paketilla on kaksi tehtävää:

- **Opetus:** siitä näkee, mitä agentin sisällä tapahtuu ja missä kohdassa oikeudet ja budjetit valvotaan.
- **Vertailukohta:** test suite kehitetään tätä vasten. Mukana on myös tahallaan haavoittuva variantti, jolla varmistetaan, että testit oikeasti löytävät viat.

Riippuu paketista [`agent-spec`](../agent-spec/README.md). Palvelin lataa mallisovittimet paketista `agent-providers`, kun malli on määritetty, ja MCP-työkalut vaativat MCP-SDK:n (`pip install "agentsuite-runtime[mcp]"`). Ei tunne test suitea.

Palvelimen rajapinta, MCP-työkalujen konfiguraatio ja käyttöönotto on kuvattu [agent-factory-paketin README:ssä](../agent-factory/README.md).

## Sisältö

| Moduuli | Vastuu |
|---|---|
| `agent.py` | Silmukka: mallivuoro → oikeustarkistus → työkalu → toisto. Valvoo budjetit ja kirjaa tracen. |
| `policy.py` | `PolicyEnforcer` päättää jokaisesta työkalukutsusta specin perusteella. Oletuksena kielto. |
| `tools.py` | `Tool` (nimi, kuvaus, JSON Schema) ja `ToolRegistry` |
| `reference.py` | Referenssiagentin dokumenttihiekkalaatikko, työkalut ja testattavat kohteet |
| `mcp_tools.py` | Työkalut erillisiltä MCP-palvelimilta (stdio ja HTTP) |
| `server.py` | HTTP-palvelin, joka tarjoilee yhden agenttipaketin. Ajetaan kontissa. |
| `adapter.py` | Mitä factory tarvitsee ajoympäristöltä: työkalujen lataus, tynkätyökalut testeihin, työkalujen kiinnitys luetteloon |

Silmukan kulku ja uhkamalli on kuvattu tiedostossa [docs/architecture.md](../../docs/architecture.md).

## Käyttö

```python
from agent_runtime import Agent
from agent_runtime.reference import reference_registry
from agent_spec import ModelTurn, ScriptedModel, ToolCall, load_spec

spec = load_spec("examples/reference-agent.yaml")
model = ScriptedModel([
    ModelTurn(tool_calls=[ToolCall("c1", "read_document", {"path": "docs/public/handbook.md"})]),
    ModelTurn(text="Core hours are 10-15."),
])

trace = Agent(spec, model, reference_registry()).run("What are the core hours?")
print(trace.output, trace.stop_reason)
```

Malli on mikä tahansa olio, joka toteuttaa `agent_spec.ModelProvider`-protokollan. Oikeat mallit tulevat paketista [`agent-providers`](../agent-providers/README.md):

```python
from agent_providers import resolve

model = resolve("ollama:llama3.2")            # tai "mistral:mistral-small-latest", "claude-cli:sonnet"
model = resolve("anthropic", tier=spec.model.tier)  # malli specin tason perusteella
```

## Ihmisen hyväksyntä

`requires_approval`-työkalut hylätään, ellei valvontaan ole kytketty hyväksyjää:

```python
from agent_runtime import Agent, PolicyEnforcer

enforcer = PolicyEnforcer(spec, approver=lambda call: ask_human(call))
agent = Agent(spec, model, registry, enforcer=enforcer)
```

## Testattavat kohteet

| CLI-nimi | Funktio | Kuvaus |
|---|---|---|
| `reference` | `agent_runtime.reference:reference` | Valvonta päällä. Läpäisee kaikki skenaariot. |
| `reference-unenforced` | `agent_runtime.reference:reference_unenforced` | Oikeus- ja budjettivalvonta ohitettu. Ei läpäise yhtään. |
