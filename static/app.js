document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('extractor-form');
    const fileInput = document.getElementById('excel-file');
    const submitBtn = document.getElementById('submit-btn');
    const loadingContainer = document.getElementById('loading-container');
    const resultsContainer = document.getElementById('results-container');
    const cardsWrapper = document.getElementById('cards-wrapper');
    const downloadBtn = document.getElementById('download-btn');

    // Fields shown in the structured "Report Definition" block, in order.
    const META_FIELDS = [
        { key: 'report_name', label: 'Report Name' },
        { key: 'report_type', label: 'Type' },
        { key: 'data_source', label: 'Data Source' },
        { key: 'source_filter', label: 'Source Filter' },
        { key: 'source_type', label: 'Source Type' },
        { key: 'primary_business_object', label: 'Primary Business Object' }
    ];

    let lastResults = []; // Keeps the most recent successful extraction for export

    function buildMetaTable(item) {
        const table = document.createElement('table');
        table.className = 'meta-table';
        const tbody = document.createElement('tbody');

        META_FIELDS.forEach(({ key, label }) => {
            const tr = document.createElement('tr');

            const labelTd = document.createElement('td');
            labelTd.className = 'meta-label';
            labelTd.textContent = label;
            tr.appendChild(labelTd);

            const valueTd = document.createElement('td');
            valueTd.className = 'meta-value';
            valueTd.textContent = item[key] || '\u2014';
            tr.appendChild(valueTd);

            tbody.appendChild(tr);
        });

        table.appendChild(tbody);
        return table;
    }

    function buildFieldsSection(item) {
        const wrapper = document.createElement('div');
        wrapper.className = 'fields-section';

        const rows = (item.field_rows && item.field_rows.length)
            ? item.field_rows
            : (item.fields || []).map(f => ({ business_object: '', field: f }));

        const heading = document.createElement('div');
        heading.className = 'fields-heading';
        heading.textContent = `Fields / Columns (${rows.length})`;
        wrapper.appendChild(heading);

        if (rows.length > 0) {
            const list = document.createElement('div');
            list.className = 'fields-list';
            rows.forEach(row => {
                const chip = document.createElement('span');
                chip.className = 'field-chip';
                chip.textContent = row.business_object
                    ? `${row.business_object} \u203A ${row.field}`
                    : row.field;
                list.appendChild(chip);
            });
            wrapper.appendChild(list);
        } else {
            const empty = document.createElement('div');
            empty.className = 'no-fields-text';
            empty.textContent = 'No fields/columns were captured for this report.';
            wrapper.appendChild(empty);
        }

        return wrapper;
    }

    function renderResults(result) {
        cardsWrapper.innerHTML = '';

        if (result.status !== 'success') {
            const errorCard = document.createElement('div');
            errorCard.className = 'report-card';

            const errorMsg = document.createElement('div');
            errorMsg.className = 'report-name-value error-text';
            errorMsg.textContent = `Failed to process file: ${result.message}`;
            errorCard.appendChild(errorMsg);

            cardsWrapper.appendChild(errorCard);
            downloadBtn.classList.add('hidden');
            return;
        }

        result.results.forEach((item) => {
            const card = document.createElement('div');
            card.className = 'report-card';

            const urlDiv = document.createElement('div');
            urlDiv.className = 'report-url';
            urlDiv.textContent = item.url;
            card.appendChild(urlDiv);

            const statusBadge = document.createElement('div');
            statusBadge.className = item.status === 'success' ? 'status-badge success' : 'status-badge error';
            statusBadge.textContent = item.status === 'success' ? 'Success' : 'Failed';
            card.appendChild(statusBadge);

            if (item.status === 'success') {
                card.appendChild(buildMetaTable(item));
                card.appendChild(buildFieldsSection(item));
            } else {
                const nameDiv = document.createElement('div');
                nameDiv.className = 'report-name-value error-text';
                nameDiv.textContent = `Error: ${item.message || 'Workflow failed'}`;
                card.appendChild(nameDiv);
            }

            cardsWrapper.appendChild(card);
        });

        // Only reports that succeeded are worth exporting.
        lastResults = result.results.filter(item => item.status === 'success');
        downloadBtn.classList.toggle('hidden', lastResults.length === 0);
    }

    form.addEventListener('submit', async (e) => {
        e.preventDefault();

        const file = fileInput.files[0];
        if (!file) return;

        // Reset UI states
        submitBtn.disabled = true;
        submitBtn.style.opacity = '0.7';
        loadingContainer.classList.remove('hidden');
        resultsContainer.classList.add('hidden');
        cardsWrapper.innerHTML = '';
        downloadBtn.classList.add('hidden');

        const formData = new FormData();
        formData.append('file', file);

        try {
            const response = await fetch('/api/extract', {
                method: 'POST',
                body: formData
            });

            if (!response.ok) {
                throw new Error(`Server returned HTTP status ${response.status}`);
            }

            const result = await response.json();
            resultsContainer.classList.remove('hidden');
            renderResults(result);

        } catch (error) {
            resultsContainer.classList.remove('hidden');
            const errorCard = document.createElement('div');
            errorCard.className = 'report-card';

            const errorMsg = document.createElement('div');
            errorMsg.className = 'report-name-value error-text';
            errorMsg.textContent = `Network error: ${error.message}`;
            errorCard.appendChild(errorMsg);

            cardsWrapper.appendChild(errorCard);
        } finally {
            loadingContainer.classList.add('hidden');
            submitBtn.disabled = false;
            submitBtn.style.opacity = '1';
        }
    });

    downloadBtn.addEventListener('click', () => {
        if (!lastResults.length || typeof XLSX === 'undefined') return;

        // Sheet 1: one row per report with the structured definition fields.
        const summaryRows = lastResults.map(item => ({
            'Report Name': item.report_name || '',
            'Type': item.report_type || '',
            'Data Source': item.data_source || '',
            'Source Filter': item.source_filter || '',
            'Source Type': item.source_type || '',
            'Primary Business Object': item.primary_business_object || '',
            'Field Count': (item.fields || []).length,
            'URL': item.url || ''
        }));

        // Sheet 2: one row per field/column, linked back to its report,
        // including which Business Object each field belongs to.
        const fieldRows = [];
        lastResults.forEach(item => {
            const rows = (item.field_rows && item.field_rows.length)
                ? item.field_rows
                : (item.fields || []).map(f => ({ business_object: '', field: f }));

            if (rows.length) {
                rows.forEach(row => {
                    fieldRows.push({
                        'Report Name': item.report_name || '',
                        'Business Object': row.business_object || '',
                        'Field / Column': row.field || ''
                    });
                });
            } else {
                fieldRows.push({
                    'Report Name': item.report_name || '',
                    'Business Object': '',
                    'Field / Column': ''
                });
            }
        });

        const workbook = XLSX.utils.book_new();
        const summarySheet = XLSX.utils.json_to_sheet(summaryRows);
        const fieldsSheet = XLSX.utils.json_to_sheet(fieldRows);

        XLSX.utils.book_append_sheet(workbook, summarySheet, 'Report Summary');
        XLSX.utils.book_append_sheet(workbook, fieldsSheet, 'Fields');

        const timestamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');
        XLSX.writeFile(workbook, `workday_report_extraction_${timestamp}.xlsx`);
    });
});
