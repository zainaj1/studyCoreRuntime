import { AgentCoreApplication, type AgentCoreApplicationProps } from '@aws/agentcore-cdk';
import { CfnOutput, Stack, type StackProps } from 'aws-cdk-lib';
import { PolicyStatement } from 'aws-cdk-lib/aws-iam';
import { Construct } from 'constructs';

export interface AgentCoreStackProps extends StackProps {
  /** Props for the AgentCore application, produced by transformAgentCoreJson from agentcore/agentcore.json. */
  application: AgentCoreApplicationProps;
}

/**
 * The stack the AgentCore CLI deploys. Everything declared in agentcore/agentcore.json is
 * created by the AgentCoreApplication construct. Add your own resources below it and wire
 * them to your runtimes and harnesses through the application's accessors.
 */
export class AgentCoreStack extends Stack {
  public readonly application: AgentCoreApplication;

  constructor(scope: Construct, id: string, props: AgentCoreStackProps) {
    super(scope, id, props);
    this.application = new AgentCoreApplication(this, 'Application', props.application);

    const agent = this.application.runtime('agent');
    new CfnOutput(this, 'RuntimeArn', { value: agent.runtimeArn });
    const required = (name: string): string => {
      const value = process.env[name]?.trim();
      if (!value) throw new Error(`Set ${name} from the tools stack outputs before synthesis`);
      return value;
    };
    const bucket = required('DOCUMENTS_BUCKET');
    const gatewayUrl = required('GATEWAY_URL');
    const gatewayId = new URL(gatewayUrl).hostname.split('.')[0];
    agent.addEnvironmentVariable('GATEWAY_URL', gatewayUrl);
    agent.addEnvironmentVariable('GATEWAY_REGION', this.region);
    agent.addEnvironmentVariable('DOCUMENTS_BUCKET', bucket);
    agent.addEnvironmentVariable('TOOL_TARGET_PREFIX', process.env.TOOL_TARGET_PREFIX || 'studycore-dev');
    // Each role's former name is still read from the deployer's environment.
    const defaults: Record<string, { formerly?: string; model: string }> = {
      INTAKE: { formerly: 'VISION', model: 'us.anthropic.claude-sonnet-4-6' },
      PLAN: { model: 'us.anthropic.claude-sonnet-4-6' },
      RESEARCH: { model: 'us.anthropic.claude-haiku-4-5-20251001-v1:0' },
      WRITE: { formerly: 'COMPOSITION', model: 'us.anthropic.claude-sonnet-4-6' },
      DIAGRAM: { model: 'us.anthropic.claude-sonnet-4-6' },
      VERIFY: { formerly: 'REVIEW', model: 'us.anthropic.claude-haiku-4-5-20251001-v1:0' },
    };
    for (const [role, { formerly, model: fallback }] of Object.entries(defaults)) {
      const key = `BEDROCK_${role}_MODEL_ID`;
      const model = process.env[key]
        || (formerly && process.env[`BEDROCK_${formerly}_MODEL_ID`])
        || process.env.BEDROCK_MODEL_ID
        || fallback;
      agent.addEnvironmentVariable(key, model);
    }
    agent.addEnvironmentVariable(
      'WEB_SEARCH_TOOL_NAME',
      required('WEB_SEARCH_TOOL_NAME'),
    );

    const jobArn = `arn:${this.partition}:s3:::${bucket}/users/*/jobs/*`;
    agent.addToRolePolicy(new PolicyStatement({
      actions: ['s3:GetObject', 's3:PutObject'],
      resources: [`${jobArn}/status.json`],
    }));
    agent.addToRolePolicy(new PolicyStatement({
      actions: ['s3:GetObject'],
      resources: [`${jobArn}/outputs/study-guide.pdf`],
    }));
    agent.addToRolePolicy(new PolicyStatement({
      actions: ['bedrock-agentcore:InvokeGateway'],
      resources: [this.formatArn({
        service: 'bedrock-agentcore', resource: 'gateway',
        resourceName: gatewayId,
      })],
    }));
  }
}
