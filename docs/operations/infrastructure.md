# Infrastructure decisions

[Documentation](../README.md#operations) · Interview of December 14, 2026

## Development today

Keep Jupiter and the home cluster. Continue [Delve](../delve/stories/README.md)
with one processing pipeline. When adding a new inference task, keep model
selection and worker addresses out of the research logic. Cloud deployment
can wait.

## Production direction

**I1–I2, I30–I31.** The cloud service must work with all six home computers
off. The owner can still prepare central collections at home and publish
the results. Never route production users' work to the home cluster, even
during outages. Preserve the ability to change cloud providers and keep
encrypted backups in a separate region.

### Who pays

| Work | Production decision |
| --- | --- |
| Reading and search (I17–I20) | Users can browse sources, read shared research, explore saved graphs and run basic semantic searches without an API key. The platform hosts and funds query and document embeddings. Personal storage and processing have quotas. |
| AI-assisted research (I3–I6, I16) | Initially, researchers bring their own keys. They can register several supported providers and choose models by task, with recommended defaults. Whoever initiates work pays, including on shares and forks. |
| OCR and transcription (I21–I22) | Researchers authorize sending originals to approved external services and pay through their own accounts. |

**I7–I11.** Authorized jobs can continue after sign-out. Estimate expensive
operations as a range and request approval above the researcher's threshold.
Pause at spending limits and resume from checkpoints. Record any provider
switch in the audit trail. Only preauthorized alternatives that satisfy
privacy and spending rules may take over.

### Who can see what

**I12–I15.** Document restrictions follow shares, forks and derived
information. AI comparison requires a provider permitted by every contributing
source. Manual comparison remains available to authorized readers.

**I23–I27.** Use managed production sign-in with MFA for registering keys
or initiating chargeable work. Protect credentials with a cloud key
management service independently of login passwords. Administrators can
inspect status but cannot display keys. Revocation or replacement stops
new use of the old key. Pause affected jobs and retain checkpoints.

**I28–I29.** Administrators need explicit permission to view private
research. Keep research content out of operational logs by default.
Temporary diagnostic capture requires consent for the specific operation.
Preserve the researcher's private audit trail.

## Deferred

Choose vendors, any future platform billing model and recovery targets
closer to launch. The interview closed without adopting a one-hour data
loss target or choosing a different interval (I32–I32.1).
