#!/usr/bin/env bash
# Retail Ops Analytics: one-time Google Cloud setup. Paste into Cloud Shell.
# Creates a project, links billing, sets a small budget alert, and lets ONLY the
# GitHub repo spark-829/retail-ops-analytics run BigQuery jobs (keyless, no JSON key).
set -uo pipefail
REPO="spark-829/retail-ops-analytics"
PROJECT_ID="retail-ops-$(date +%m%d)-$((RANDOM % 9000 + 1000))"
SA_NAME="dbt-runner"

echo "== 1/6 Creating project $PROJECT_ID"
gcloud projects create "$PROJECT_ID" --name="Retail Ops Analytics" || exit 1
gcloud config set project "$PROJECT_ID" >/dev/null
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')

echo "== 2/6 Linking billing"
BILLING=$(gcloud billing accounts list --filter=open=true --format='value(name)' | head -1)
BILLING=${BILLING#billingAccounts/}
if [ -z "$BILLING" ]; then echo "STOP: no open billing account found. Create one first (step B)."; exit 1; fi
gcloud billing projects link "$PROJECT_ID" --billing-account="$BILLING" || exit 1

echo "== 3/6 Turning on APIs (takes about a minute)"
gcloud services enable bigquery.googleapis.com iam.googleapis.com iamcredentials.googleapis.com \
  sts.googleapis.com cloudresourcemanager.googleapis.com billingbudgets.googleapis.com || exit 1

echo "== 4/6 Budget alert (emails at 50%, 90%, 100%)"
CUR=$(gcloud billing accounts describe "$BILLING" --format='value(currencyCode)' 2>/dev/null)
case "$CUR" in PHP) AMT="60PHP";; ""|USD) AMT="1USD";; *) AMT="";; esac
BUDGET_OK=no
if [ -n "$AMT" ] && gcloud billing budgets create --billing-account="$BILLING" \
     --display-name="retail-ops-analytics alert" --budget-amount="$AMT" \
     --filter-projects="projects/$PROJECT_NUMBER" \
     --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 --threshold-rule=percent=1.0; then
  BUDGET_OK="yes ($AMT)"
fi

echo "== 5/6 Service account with BigQuery rights only"
gcloud iam service-accounts create "$SA_NAME" --display-name="dbt runner (GitHub Actions)" || exit 1
SA="$SA_NAME@$PROJECT_ID.iam.gserviceaccount.com"
sleep 10
for ROLE in roles/bigquery.jobUser roles/bigquery.dataEditor; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$SA" --role="$ROLE" --condition=None >/dev/null || exit 1
done

echo "== 6/6 Keyless login for GitHub Actions (only $REPO)"
gcloud iam workload-identity-pools create github --location=global --display-name="GitHub Actions" || exit 1
gcloud iam workload-identity-pools providers create-oidc retail-ops --location=global \
  --workload-identity-pool=github --display-name="retail-ops-analytics" \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
  --attribute-condition="assertion.repository=='$REPO'" || exit 1
gcloud iam service-accounts add-iam-policy-binding "$SA" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/attribute.repository/$REPO" >/dev/null || exit 1

echo
echo "================ COPY EVERYTHING BELOW AND SEND IT TO CLAUDE ================"
echo "GCP_PROJECT_ID=$PROJECT_ID"
echo "GCP_SERVICE_ACCOUNT=$SA"
echo "GCP_WIF_PROVIDER=projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/providers/retail-ops"
echo "BUDGET_ALERT=$BUDGET_OK"
echo "=============================================================================="
