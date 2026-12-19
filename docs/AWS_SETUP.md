# Bedrock diagnosis

Dependency Doctor uses the [Strands Bedrock provider](https://strandsagents.com/docs/api/python/strands.models.bedrock/)
with non-streaming Converse. The default model is
[Amazon Nova Lite](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-lite.html)
in us-east-1. AI requests can incur AWS charges.

## Enable the agent

1. Activate the project virtual environment. Run
   `python -m pip install -r requirements-dev.txt`. For an existing runtime
   installation, add only `python -m pip install -r cloud/requirements-ai.txt`.
2. Select an AWS profile with `export AWS_PROFILE=your-profile` or use an
   IAM role. See [Boto3 credentials](https://boto3.amazonaws.com/v1/documentation/api/latest/guide/credentials.html).
   Keep keys out of the repository.
3. Grant the runtime identity [model invocation access](../infrastructure/iam-policy.json).
   The sample policy grants [Converse](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html)
   access to the default model through `bedrock:InvokeModel`. For another
   model or region, adjust both the policy and configuration. The model
   must support tool use.
4. Set these values in the root ignored `.env` and restart the service.
   The GitHub service also reads `cloud/.env`, which overrides the root
   file. Shell variables take precedence.

```dotenv
AI_ENABLED=true
AWS_REGION=us-east-1
BEDROCK_MODEL_ID=amazon.nova-lite-v1:0
AI_TIMEOUT_SECONDS=30
```

To check live connectivity, run `python -m scripts.check_bedrock` from the
repository root. It uses the cloud settings and sends only evidence from
the synthetic GitHub example. Success requires a validated diagnosis of
the removed email field. Run `python -m pytest tests/integration/test_agent.py -q`
for offline tests.

## Try the API

Start the local API with `python -m backend.main`. In another shell, send
the synthetic snapshot or a trusted local Git repository path.

```sh
curl -sS http://127.0.0.1:8000/agent/diagnose \
  -H 'Content-Type: application/json' \
  --data-binary @shared/examples/github-analysis.json

curl -sS http://127.0.0.1:8000/agent/diagnose \
  -H 'Content-Type: application/json' \
  -d '{"repository_path":"/absolute/path/to/repo"}'
```

For a live PR, start the [GitHub service](GITHUB_SETUP.md) and use its
authenticated endpoint with the same session and body as `/github/analyze`.

```sh
curl -sS http://127.0.0.1:8001/agent/diagnose \
  -H "Authorization: Bearer $DD_SESSION" \
  -H 'Content-Type: application/json' \
  -d '{"owner":"octo","repository":"demo","pull_request_number":1}'
```

The local route accepts `focus` as a query parameter. The cloud route
accepts it in the JSON body. It selects the graph neighborhood only.
See the [response schema](../shared/schemas/diagnosis-response.json).

## Interpreting the result

After successful static analysis the API returns HTTP 200 and preserves
the entire graph and analysis, including incomplete-analysis warnings.
Input errors and authentication failures keep their normal HTTP errors.

| ai.status | Meaning |
| --- | --- |
| ok | Review the proposed fixes and tests in ai.findings. |
| disabled | AI_ENABLED is false. No model was called. |
| no_changes | No changed source files were reported. No model was called. |
| unavailable | Check SDK installation, AWS credentials, model access, region and service availability. |
| timeout | The agent exceeded its request time budget. |
| invalid_response | The returned advice failed validation or was absent. |

Only explicit diagnosis requests with AI enabled send analysis facts to
Bedrock. These include relative paths, identifiers, changed field names,
line numbers, dependency chains and risk information. Those details may
be sensitive. The agent has no tools for reading files, executing commands
or applying patches. It receives parsed declarations and contract changes
without raw file maps, patches, GitHub tokens or absolute repository roots.

The agent examines at most 12 cases, prioritizing observed incompatible
uses. It has a six-turn limit and can return up to five findings. A
`review` finding identifies a change without a confirmed consumer failure.
Static evidence supplies the path, line, symbol and field. Validation checks
case IDs, failure codes, explicit identifier references and JS/TS file
references. Free-form reasoning can still be wrong. Code examples illustrate
possible migrations and need review, especially when a removed field and
an added field may have different meanings.
