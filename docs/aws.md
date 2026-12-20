# AWS integration (not deployed by this repository)

1. Use a private S3 bucket with block public access, encryption, lifecycle policy.
2. Build from repository root: `docker buildx build --platform linux/arm64 -f agentcore/Dockerfile -t YOUR_ECR_IMAGE --push .`. Choose architecture supported by target AgentCore platform. Verify Deno/Typst extras on target ARM64.
3. Create an AgentCore Runtime with HTTP protocol, port 8080, IAM inbound auth and serverless microVM compute. Set ARTIFACT_BUCKET, AWS_REGION, AGENT_MODE=claude, CLAUDE_CODE_USE_BEDROCK=1 and approved ANTHROPIC_MODEL. Start with idle timeout 300 seconds, maximum lifetime 3600 seconds; verify current region and runtime type supports these settings.
4. Execution role: Bedrock InvokeModel/InvokeModelWithResponseStream for approved model/profile; S3 PutObject for artifacts/* and workspaces/*; required AgentCore platform ECR/log permissions. No broad administrative permissions.
5. Example Fargate task role: bedrock-agentcore:InvokeAgentRuntime and bedrock-agentcore:StopRuntimeSession scoped to runtime ARN/endpoint per AWS IAM documentation, s3:GetObject scoped to artifacts/*; kms:Decrypt if SSE-KMS.
6. Integrate backend.main routes into existing backend. Set AGENT_RUNTIME_ARN, ARTIFACT_BUCKET, ARTIFACT_ORIGIN and APP_FRAME_ANCESTORS. Protect both origins with appropriate upstream access control. Do not assume the parent page login protects child URLs.
7. Copy frontend/src into existing AI tab or build standalone with npm ci && npm run build. Ensure artifact URLs (including static asset paths) route to the BFF and never to the SPA fallback.
8. Deploy with synthetic data. Verify completed export + file retrieval + all frames + no agent runtime invocation during artifact reads. Check CloudWatch session stop and billing.

References:
- https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-service-contract.html
- https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-stop-session.html
- https://github.com/aws-samples/sample-claude-code-web-agent-on-bedrock-agentcore
- https://marimo-team.github.io/marimo-studio/guide/run-and-share

## Phase 1A project library

For an approved synthetic-data shared scope only, set PROJECT_LIBRARY_SCOPE=shared after validating upstream authentication for every API and artifact request. Do not enable for mixed-access users before per-project authorization exists. The BFF requires s3:PutObject and s3:GetObject on projects/*, s3:ListBucket restricted to projects/ prefixes. Runtime additionally requires s3:GetObject on workspaces/* to restore input snapshots (never execute saved arbitrary source). Records are immutable; configure lifecycle/retention consistent with bookmarked artifacts. No new service is required. Actual AWS calls and policies remain unverified.
