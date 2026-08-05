#!/bin/bash
# scripts/build_docs.sh
# Convert all .md files to HTML and build docs site for /docs/ route
# Pattern from auto-cut-live (gold-on-black landing page)

set -euo pipefail

cd /workspace/autosu-studio

OUTPUT_DIR="${OUTPUT_DIR:-/tmp/autosu-docs-html}"
mkdir -p "$OUTPUT_DIR"

echo "=== Converting .md → .html ==="

# Counter
count=0

# Find all .md files (except deploy/manual and deploy/proposal)
for md_file in $(find . -name "*.md" -not -path "./.git/*" -not -path "./deploy/manual/*" -not -path "./deploy/proposal/*" -not -path "./node_modules/*" | sort); do
  # Compute output path: strip leading "./", change .md to .html
  rel_path="${md_file#./}"
  html_path="$OUTPUT_DIR/${rel_path%.md}.html"
  
  # Create subdir
  mkdir -p "$(dirname "$html_path")"
  
  # Pandoc convert with custom CSS
  pandoc "$md_file" \
    -o "$html_path" \
    --standalone \
    --metadata title="AutoSu Studio Docs" \
    --metadata charset=utf-8 \
    --css="/docs/assets/docs.css" \
    --include-before-body=/workspace/autosu-studio/scripts/_docs_nav.html \
    --include-after-body=/workspace/autosu-studio/scripts/_docs_footer.html \
    --no-highlight
  
  count=$((count + 1))
done

echo "  Converted: $count files"

# Copy assets
cp -r scripts/_docs_assets/* "$OUTPUT_DIR/assets/" 2>/dev/null || mkdir -p "$OUTPUT_DIR/assets"

# Create index.html
cat > "$OUTPUT_DIR/index.html" <<'EOF'
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>AutoSu Studio — Documentation</title>
<link rel="stylesheet" href="/docs/assets/docs.css">
</head>
<body>
<header>
  <h1>📚 AutoSu Studio Documentation</h1>
  <p>Complete developer + ops + business docs for AutoSu Studio v1.4.2</p>
</header>

<main>
  <h2>Getting Started</h2>
  <ul class="docs-grid">
    <li><a href="/docs/README.html">📖 README</a><span>Project overview + quick start</span></li>
    <li><a href="/docs/CHANGELOG.html">📜 CHANGELOG</a><span>User-facing versions</span></li>
    <li><a href="/docs/GLOSSARY.html">📖 GLOSSARY</a><span>100+ terms explained</span></li>
  </ul>

  <h2>Architecture & Design</h2>
  <ul class="docs-grid">
    <li><a href="/docs/ARCHITECTURE.html">🏛️ ARCHITECTURE</a><span>System architecture, 7 data flow diagrams</span></li>
    <li><a href="/docs/docs/DEPLOYMENT_TOPOLOGY.html">🌐 Network diagram</a><span>Ports, DNS, SSL, firewall</span></li>
    <li><a href="/docs/docs/DESIGN_SYSTEM.html">🎨 Design system</a><span>UI tokens, components</span></li>
    <li><a href="/docs/docs/adr/README.html">📐 12 ADRs</a><span>Architecture Decision Records</span></li>
  </ul>

  <h2>Development</h2>
  <ul class="docs-grid">
    <li><a href="/docs/CONTRIBUTING.html">🤝 CONTRIBUTING</a><span>Code style, PR process</span></li>
    <li><a href="/docs/docs/ONBOARDING.html">👋 Onboarding</a><span>New dev 1-week plan</span></li>
    <li><a href="/docs/docs/RECIPES/add-model.html">🍳 Add ASR model</a><span>Recipe</span></li>
    <li><a href="/docs/docs/RECIPES/add-template.html">🍳 Add template</a><span>Recipe</span></li>
    <li><a href="/docs/docs/RECIPES/add-language.html">🍳 Add language</a><span>Recipe</span></li>
    <li><a href="/docs/docs/RECIPES/add-router.html">🍳 Add API router</a><span>Recipe</span></li>
  </ul>

  <h2>Operations</h2>
  <ul class="docs-grid">
    <li><a href="/docs/RUNBOOK.html">📘 RUNBOOK</a><span>Day-to-day ops</span></li>
    <li><a href="/docs/TROUBLESHOOTING.html">🔧 TROUBLESHOOTING</a><span>18 issue sections</span></li>
    <li><a href="/docs/docs/BACKUP_RESTORE.html">💾 Backup & DR</a><span>MySQL, files, 4 restore scenarios</span></li>
    <li><a href="/docs/docs/PERFORMANCE.html">⚡ Performance</a><span>Benchmarks, VRAM</span></li>
    <li><a href="/docs/docs/LOAD_TESTING.html">🏋️ Load testing</a><span>6 test scenarios</span></li>
    <li><a href="/docs/docs/METRICS.html">📊 Metrics</a><span>System, app, DB metrics</span></li>
  </ul>

  <h2>Security & Compliance</h2>
  <ul class="docs-grid">
    <li><a href="/docs/SECURITY.html">🔒 SECURITY</a><span>Secrets handling</span></li>
    <li><a href="/docs/docs/SECURITY_AUDIT.html">🔒 Security audit</a><span>15 recommendations</span></li>
    <li><a href="/docs/docs/COMPLIANCE.html">📋 Compliance</a><span>PDPA, GDPR, CCPA</span></li>
  </ul>

  <h2>Business</h2>
  <ul class="docs-grid">
    <li><a href="/docs/docs/COST_ANALYSIS.html">💰 Cost analysis</a><span>$56/month, $0.056/job</span></li>
    <li><a href="/docs/docs/CAPACITY_PLANNING.html">📈 Capacity planning</a><span>5 scaling tiers</span></li>
    <li><a href="/docs/docs/USER_PERSONAS.html">👥 User personas</a><span>5 user types</span></li>
  </ul>

  <h2>API & Webhooks</h2>
  <ul class="docs-grid">
    <li><a href="/docs/docs/API.html">📡 API reference</a><span>52 endpoints</span></li>
    <li><a href="/docs/docs/WEBHOOKS.html">🔔 Webhooks spec</a><span>Events, HMAC, retry</span></li>
  </ul>

  <h2>Reference</h2>
  <ul class="docs-grid">
    <li><a href="/docs/DATABASE.html">🗄️ DATABASE</a><span>Schema, ER diagram</span></li>
    <li><a href="/docs/PLAN.html">📋 PLAN</a><span>Roadmap</span></li>
    <li><a href="/docs/docs/INCIDENTS.html">🚨 INCIDENTS</a><span>10 postmortems</span></li>
    <li><a href="/docs/docs/MIGRATION_FROM_V3.html">🔄 Migration v3 → Studio</a><span>Rebuild history</span></li>
  </ul>
</main>

<footer>
  <p>Last updated: 2026-08-05 · AutoSu Studio v1.4.2 · <a href="https://github.com/lnwsj/autosu-studio">GitHub</a></p>
</footer>
</body>
</html>
EOF

# Count files
total=$(find "$OUTPUT_DIR" -name "*.html" | wc -l)
size=$(du -sh "$OUTPUT_DIR" | cut -f1)
echo ""
echo "=== Done ==="
echo "  HTML files: $total"
echo "  Total size: $size"
echo "  Output dir: $OUTPUT_DIR"
