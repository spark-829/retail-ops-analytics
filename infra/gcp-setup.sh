# Retail Ops Analytics: one-time Google Cloud setup. Paste ALL of this into Cloud Shell.
# Safe to run again: it reuses what already exists. Output is saved to ~/retail-ops-setup.txt
(
REPO="spark-829/retail-ops-analytics"
SA_NAME="dbt-runner"
fail() { echo; echo "STOP: $1"; echo "Send Claude the lines above this one."; exit 1; }

echo "== 1/6 Project"
PROJECT_ID=$(gcloud projects list --filter="name='Retail Ops Analytics'" --format='value(projectId)' | head -1)
if [ -z "$PROJECT_ID" ]; then
  PROJECT_ID="retail-ops-$(date +%m%d)-$((RANDOM % 9000 + 1000))"
  gcloud projects create "$PROJECT_ID" --name="Retail Ops Analytics" || fail "could not create the project"
fi
echo "using project $PROJECT_ID"
gcloud config set project "$PROJECT_ID" >/dev/null 2>&1
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')

echo "== 2/6 Billing"
BILLING=$(gcloud billing accounts list --filter=open=true --format='value(name)' 2>/dev/null | head -1)
BILLING=${BILLING#billingAccounts/}
if [ -n "$BILLING" ]; then
  gcloud billing projects link "$PROJECT_ID" --billing-account="$BILLING" >/dev/null || fail "could not link billing"
  MODE="billing"
else
  echo "No active billing account: continuing in BigQuery sandbox mode (free, no card)."
  MODE="sandbox"
fi

echo "== 3/6 Turning on APIs (about a minute)"
APIS="bigquery.googleapis.com iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com cloudresourcemanager.googleapis.com"
[ "$MODE" = billing ] && APIS="$APIS billingbudgets.googleapis.com"
gcloud services enable $APIS || fail "could not turn on the APIs"

echo "== 4/6 Budget alert"
BUDGET="skipped (sandbox)"
if [ "$MODE" = billing ]; then
  CUR=$(gcloud billing accounts describe "$BILLING" --format='value(currencyCode)' 2>/dev/null)
  case "$CUR" in PHP) AMT="60PHP";; ""|USD) AMT="1USD";; *) AMT="";; esac
  if gcloud billing budgets list --billing-account="$BILLING" --format='value(displayName)' 2>/dev/null | grep -q "retail-ops-analytics alert"; then
    BUDGET="already set"
  elif [ -n "$AMT" ] && gcloud billing budgets create --billing-account="$BILLING" \
       --display-name="retail-ops-analytics alert" --budget-amount="$AMT" \
       --filter-projects="projects/$PROJECT_NUMBER" \
       --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 --threshold-rule=percent=1.0 >/dev/null; then
    BUDGET="set ($AMT)"
  else
    BUDGET="FAILED, set it by hand"
  fi
fi

echo "== 5/6 Service account with BigQuery rights only"
SA="$SA_NAME@$PROJECT_ID.iam.gserviceaccount.com"
gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 || \
  gcloud iam service-accounts create "$SA_NAME" --display-name="dbt runner (GitHub Actions)" || fail "could not create the service account"
sleep 10
for ROLE in roles/bigquery.jobUser roles/bigquery.dataEditor; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$SA" --role="$ROLE" --condition=None >/dev/null || fail "could not grant $ROLE"
done

echo "== 6/6 Keyless login for GitHub Actions (only $REPO)"
gcloud iam workload-identity-pools describe github --location=global >/dev/null 2>&1 || \
  gcloud iam workload-identity-pools create github --location=global --display-name="GitHub Actions" || fail "could not create the identity pool"
gcloud iam workload-identity-pools providers describe retail-ops --location=global --workload-identity-pool=github >/dev/null 2>&1 || \
  gcloud iam workload-identity-pools providers create-oidc retail-ops --location=global \
    --workload-identity-pool=github --display-name="retail-ops-analytics" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
    --attribute-condition="assertion.repository=='$REPO'" || fail "could not create the identity provider"
gcloud iam service-accounts add-iam-policy-binding "$SA" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/attribute.repository/$REPO" >/dev/null || fail "could not link GitHub to the service account"

echo
echo "================ COPY EVERYTHING BELOW AND SEND IT TO CLAUDE ================"
echo "GCP_PROJECT_ID=$PROJECT_ID"
echo "GCP_SERVICE_ACCOUNT=$SA"
echo "GCP_WIF_PROVIDER=projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/providers/retail-ops"
echo "MODE=$MODE"
echo "BUDGET_ALERT=$BUDGET"
echo "=============================================================================="
) 2>&1 | tee ~/retail-ops-setup.txt
