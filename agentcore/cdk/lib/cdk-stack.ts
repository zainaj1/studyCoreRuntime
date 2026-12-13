import { AgentCoreApplication, type AgentCoreApplicationProps } from '@aws/agentcore-cdk';
import { Stack, type StackProps } from 'aws-cdk-lib';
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
    agent.addEnvironmentVariable(
      'GATEWAY_URL',
      'https://studycore-dev-tools-pmogub19jp.gateway.bedrock-agentcore.us-east-2.amazonaws.com/mcp',
    );
    agent.addEnvironmentVariable('GATEWAY_REGION', 'us-east-2');
    agent.addEnvironmentVariable('DOCUMENTS_BUCKET', 'studycore-dev-storage-documents7e5b2978-vj9xxmdyvi4y');
    agent.addEnvironmentVariable('TOOL_TARGET_PREFIX', 'studycore-dev');
    // Keep the deployed model explicit; select a vision-capable model/profile with account access.
    const modelId = process.env.BEDROCK_MODEL_ID;
    if (!modelId) throw new Error('Set BEDROCK_MODEL_ID before synthesis or deployment');
    agent.addEnvironmentVariable('BEDROCK_MODEL_ID', modelId);
    const visionModelId = process.env.BEDROCK_VISION_MODEL_ID || modelId;
    agent.addEnvironmentVariable('BEDROCK_VISION_MODEL_ID', visionModelId);

    const jobArn = 'arn:aws:s3:::studycore-dev-storage-documents7e5b2978-vj9xxmdyvi4y/users/*/jobs/*';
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
        resourceName: 'studycore-dev-tools-pmogub19jp',
      })],
    }));
  }
}
