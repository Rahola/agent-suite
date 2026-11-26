# agent-providers

Model adapters behind one interface (`agent_spec.ModelProvider`). The same agent loop can run on different models by changing one string, for example `mistral:mistral-small-latest` or `ollama:llama3.2`.

Depends only on [`agent-spec`](../agent-spec/README.md).

## Three ways to reach a model

| Way | When | Built-in profiles | Tool calls |
|---|---|---|---|
| **API key** | You pay per use for the provider's API | `anthropic`, `openai`, `mistral` | Native |
| **Local** | The model runs on your own machine or network | `ollama` | Native, or prompted if the model does not support tools |
| **Subscription** | You have a monthly subscription (e.g. Claude Pro/Max), no API key | `claude-cli` | Prompted |

A model reference has the form `profile:model`. A `profile` alone chooses the model by the spec's `model.tier` field, if the profile defines tiers.

## Quick start

```bash
# Which profiles exist and whether the credentials are in place
agent-providers list

# Live conformance check: text, tool call, tool result, tokens
agent-providers check mistral:mistral-small-latest ollama:llama3.2 claude-cli:sonnet

# Run the reference agent with one task on a real model
agent-suite run examples/reference-agent.yaml "What are the core hours?" --model ollama:llama3.2
```

Always run `check` before trusting a comparison that includes the model. If the model cannot make tool calls, every other result is meaningless.

## API key

The key is read from an environment variable. It is never written into a file.

| Profile | Environment variable | Notes |
|---|---|---|
| `anthropic` | `ANTHROPIC_API_KEY` | Uses the official Anthropic SDK. An `ant auth login` profile also works. |
| `openai` | `OPENAI_API_KEY` | Always give the model yourself: `openai:<model>` |
| `mistral` | `MISTRAL_API_KEY` | A La Plateforme key |

```bash
export MISTRAL_API_KEY=...
agent-providers check mistral:mistral-small-latest
```

`openai` and `mistral` use the same adapter (OpenAI-compatible Chat Completions). The same adapter works for most other providers and gateways too, when you add a profile with its own `base_url`.

## Local Ollama

```bash
ollama serve
ollama pull llama3.2
agent-providers check ollama:llama3.2
```

- No key is needed. The default address is `http://localhost:11434/v1`. Ollama's own variable `OLLAMA_HOST` (e.g. `ollama:11434` or `http://gpu-machine:11434`) moves it, which is enough for an agent running in a container. A profile's `base_url` in the providers file takes precedence over it.
- Native tool calls need a model that supports them. If `check` fails at "tool call", set `tool_mode: prompted` in the profile.
- Small local models can have a short default context, so a long conversation is cut off silently. Check the model's settings if the results get worse as the run goes on.

## Subscription

Monthly subscriptions do not include an API key. With a subscription, the model is reached through the provider's own command-line tool, signed in with the subscription. The bridge runs the tool once per model turn and uses it purely as a text model: the tool's own tools are switched off on the command line, and the agent's tool calls are handled in the prompt.

```bash
claude            # sign in once with the subscription
agent-providers check claude-cli:sonnet
```

Good to know:

- **Check the terms of use.** Subscriptions are meant for personal use with the provider's own tools. Large-scale automated runs on a subscription may be against the terms or hit usage limits. The provider's terms decide, and they change. For continuous and extensive testing, an API key is the right tool.
- **An API key in the environment is ignored.** `claude-cli` removes `ANTHROPIC_API_KEY` from the subprocess's environment, because otherwise the tool would bill the key, not the subscription.
- **Slower and more expensive in tokens.** Every turn starts a process and sends the whole conversation again.
- **The result is not directly comparable with native tool calls.** The prompted protocol is a different task for the model. Reports show the mode (`prompted tool calling`).
- **Only `claude-cli` has been tried for real.** There are example profiles for the ChatGPT and Mistral subscription command-line tools in [`examples/providers.example.yaml`](../../examples/providers.example.yaml), but they have not been run. Check the command from the tool's own documentation and run `check`.

## Custom profiles

Profiles are read from `./providers.yaml`, from the file the environment variable `AGENT_SUITE_PROVIDERS` points to, or with the `--config` option. An entry with the same name is merged on top of the built-in profile.

```yaml
profiles:
  ollama:                      # change a built-in profile
    base_url: http://gpu-machine:11434/v1
  my-gateway:                  # add a new one
    kind: openai-compatible
    base_url: https://llm.example.com/v1
    api_key_env: MY_KEY
    default_model: production-model
    params:
      temperature: 0
```

| Field | Applies to | Description |
|---|---|---|
| `kind` | all | `anthropic`, `openai-compatible` or `cli` |
| `access` | all | `api`, `local` or `subscription`. Shown in reports. |
| `prices` | `api` profiles | EUR per million input and output tokens, per model, e.g. `prices: {my-model: {input: 0.40, output: 2.00}}`. With a price, token usage is turned into EUR (e.g. `agent-factory build --model … --budget-eur`); subscription and local profiles have no price and are never counted in EUR |
| `default_model`, `tiers` | all | The model when the reference has only the profile |
| `tool_mode` | openai-compatible | `native` (default) or `prompted` |
| `timeout_s` | all | Timeout of one call |
| `base_url`, `api_key_env`, `headers` | openai-compatible | Address, the key's environment variable, fixed headers |
| `params` | openai-compatible | Extra fields sent in the request as they are, e.g. `temperature` or `max_tokens` |
| `max_output_tokens`, `effort` | anthropic | Maximum length of the answer and the level of reasoning |
| `refusal_fallback` | anthropic | See below. Default `false`. |
| `command`, `output`, `unset_env` | cli | Command with the placeholders `{model}`, `{system}`, `{prompt}`; output format (`text` or `claude-json`); environment variables to remove |

A key cannot be written into a profile: unknown fields, such as `api_key`, are rejected.

## Design decisions

- **No default parameters for the OpenAI-compatible adapter.** Providers disagree on field names (e.g. the maximum length of the answer), so the adapter sends nothing you do not set yourself in `params`.
- **No temperature and no forced tool choice are sent to Claude models.** The newest models reject them.
- **The refusal fallback model is off by default.** The Claude API can run a request on another model if the first refuses. In a comparison it would distort the result, because the answer would not come from the model being measured. A refusal shows in the trace (`finish_reason: refusal`). The fallback is turned on with `refusal_fallback: true`.
- **The model's own state is kept.** An adapter can return an opaque state with a turn (`provider_state`), which the loop gives back as it is. The Claude adapter uses this to return reasoning blocks unchanged.
- **The prompted protocol's conversation is JSON lines.** A tool result cannot close the delimiter and appear as another role.
- **Prices are per model, in the profile.** An `api` profile may set `prices: {model: {input: 0.40, output: 2.00}}` (EUR per million tokens). Token usage the adapters already return is then turned into euros by `cost_eur`; without a price, and always for `subscription` and `local` profiles, tokens are recorded but euros are not.

## Not there yet

- Streaming, images and inputs other than text.
- Bedrock, Vertex and Foundry as profile types of their own.
