<template>
    <div class="variable-inversion-page container-fluid px-0">
        <div class="logo-section mb-4">
            <LogoLine
                :logos="[
                    { src: '/logos/sztaki_logo.svg', alt: 'Sztaki Logo' },
                    { src: '/logos/hs_logo.png', alt: 'HS Logo' },
                ]"
            />
        </div>

        <BackButton :prevPage="'compare'" :changePage="changePage" />

        <div v-if="info && !info.ready" class="card-pro content-card mb-4 mt-4">
            <div class="alert alert-warning mb-0">
                No inverse model is available. Train an MDN or CRPS model on the
                <b>Inverse Probabilistic Modeling</b> step (or upload one trained in this module) first.
            </div>
        </div>

        <template v-else-if="info">
            <!-- Configuration Card (the counterpart of the MCMC Configuration card) -->
            <div class="card-pro content-card mb-4 mt-4">
                <div class="d-flex align-items-center mb-4 pb-2 border-bottom">
                    <i class="bi bi-gear-wide-connected fs-4 me-2 text-primary"></i>
                    <h2 class="h4 mb-0">Variable Inversion Configuration</h2>
                </div>

                <p class="text-muted mb-4">
                    Instead of an MCMC update, the trained inverse {{ info.modelType }} model maps the measurement
                    straight to the posterior of {{ info.outputs.join(", ") }}: it draws posterior samples,
                    estimates the MAP and plots the posterior against the prior (the training parameters).
                </p>

                <div v-if="!info.hasMeasurement" class="alert alert-warning mb-0">
                    No measurement yet. Upload it on the
                    <a href="#" @click.prevent="changePage('measurements')">Definition Of Measurements</a> step.
                </div>
                <div v-else-if="info.unlinked.length" class="alert alert-warning mb-0">
                    These model QoIs aren't linked to a measurement: <b>{{ info.unlinked.join(", ") }}</b>.
                    Link them on the <a href="#" @click.prevent="changePage('compare')">Link QoI And Measurement</a> step.
                </div>

                <template v-else>
                    <div class="row g-4 align-items-end">
                        <div v-if="info.rows.length > 1" class="col-md-3">
                            <label for="measurementRow" class="form-label fw-bold small text-uppercase text-muted">Measurement Row</label>
                            <select id="measurementRow" class="form-select" v-model.number="page.selectedRow">
                                <option v-for="(_, i) in info.rows" :key="i" :value="i">{{ i + 1 }}</option>
                            </select>
                        </div>
                        <div class="col-md-3">
                            <label for="nPosteriorSamples" class="form-label fw-bold small text-uppercase text-muted d-flex align-items-center gap-1">
                                Posterior Samples
                                <Tooltip :content="'<p>Number of parameter samples drawn from the posterior. The MAP is the mode of a kernel density estimate of these samples.</p>'" />
                            </label>
                            <input id="nPosteriorSamples" type="number" class="form-control" v-model.number="page.nSamples" step="500" min="100" max="20000" />
                        </div>
                        <div class="col-md-3 ms-auto">
                            <button class="btn-pro w-100 py-2" @click="run" :disabled="isRunning || !rowComplete">
                                <span v-if="isRunning" class="btn-spinner me-2"></span>
                                <i v-else class="bi bi-play-circle-fill me-2"></i>
                                {{ isRunning ? "Running…" : "Run Variable Inversion" }}
                            </button>
                        </div>
                    </div>

                    <h5 class="small text-uppercase fw-bold text-muted mt-4 mb-3">Linked Measurement</h5>
                    <div class="table-responsive">
                        <table class="table table-hover align-middle custom-table border mb-0">
                            <thead>
                                <tr>
                                    <th>QoI</th>
                                    <th class="text-end">Measured Value</th>
                                </tr>
                            </thead>
                            <tbody>
                                <tr v-for="name in info.inputs" :key="name">
                                    <td class="fw-bold text-primary">{{ name }}</td>
                                    <td class="text-end font-monospace">{{ formatNumber(currentRow[name]) }}</td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                </template>
            </div>

            <!-- Results Analysis Card -->
            <div v-if="page.plot || page.stats" class="card-pro content-card mb-4">
                <div class="d-flex align-items-center mb-4 pb-2 border-bottom">
                    <i class="bi bi-bar-chart-line fs-4 me-2 text-primary"></i>
                    <h2 class="h4 mb-0">Posterior Analysis</h2>
                </div>

                <div v-if="page.warning" class="alert alert-warning">{{ page.warning }}</div>

                <div v-if="page.plot" class="plot-container mb-5">
                    <img :src="page.plot" class="img-fluid plot-img" alt="Prior and posterior distributions" />
                </div>

                <h5 v-if="page.stats" class="small text-uppercase fw-bold text-muted mb-3">Posterior Statistics</h5>
                <div v-if="page.stats" class="table-responsive">
                    <table class="table table-hover border custom-table">
                        <thead>
                            <tr>
                                <th>Parameter</th>
                                <th v-for="col in statColumns" :key="col.key" class="text-end">{{ col.label }}</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr v-for="row in page.stats" :key="row.parameter">
                                <td class="fw-bold">{{ row.parameter }}</td>
                                <td v-for="col in statColumns" :key="col.key" class="text-end font-monospace text-primary">
                                    {{ formatNumber(row[col.key]) }}
                                </td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </div>

            <div v-if="page.stats" class="card-pro content-card mb-5">
                <div class="d-flex align-items-center mb-4 pb-2 border-bottom">
                    <i class="bi bi-cloud-download fs-4 me-2 text-primary"></i>
                    <h2 class="h4 mb-0">Export Results</h2>
                </div>
                <div class="d-flex flex-wrap gap-3">
                    <OutputLoader :title="'Export Posterior Statistics'" :loading="savingStatistics" @save-file="saveStatistics" />
                    <OutputLoader :title="'Export Posterior Samples'" :loading="savingSamples" @save-file="saveSamples" />
                </div>
            </div>
        </template>
    </div>
</template>

<script>
import BackButton from "./BackButton.vue";
import Tooltip from "./Tooltip.vue";
import LogoLine from "./LogoLine.vue";
import OutputLoader from "./OutputLoader.vue";

const STAT_COLUMNS = [
    { key: "MAP", label: "MAP" },
    { key: "mean", label: "Mean" },
    { key: "std", label: "Std" },
    { key: "q2.5", label: "2.5%" },
    { key: "median", label: "Median" },
    { key: "q97.5", label: "97.5%" },
];

function downloadCsv(text, filename) {
    const url = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}

export default {
    components: { BackButton, Tooltip, LogoLine, OutputLoader },
    props: {
        variableInversionPage: { type: Object, required: true },
        socket: { type: Object, required: true },
        changePage: { type: Function, required: true },
        addPageDone: { type: Function, required: true },
        convertToBase64: { type: Function, required: true },
    },
    emits: ["set-loading"],
    data() {
        return {
            // { ready, modelType, inputs, outputs, hasMeasurement, unlinked, rows } from the server
            info: null,
            isRunning: false,
            savingSamples: false,
            savingStatistics: false,
            statColumns: STAT_COLUMNS,
        };
    },
    computed: {
        page() {
            return this.variableInversionPage;
        },
        currentRow() {
            return this.info?.rows?.[this.page.selectedRow] ?? {};
        },
        rowComplete() {
            return !!this.info?.ready && this.info.inputs.every((n) => Number.isFinite(this.currentRow[n]));
        },
    },
    methods: {
        run() {
            this.isRunning = true;
            this.$emit("set-loading", true);
            this.socket.emit("inverse_posterior", { row: this.page.selectedRow, nSamples: this.page.nSamples });
        },
        saveSamples() {
            this.savingSamples = true;
            this.socket.emit("get_inverse_posterior_samples");
        },
        saveStatistics() {
            this.savingStatistics = true;
            this.socket.emit("get_inverse_posterior_statistics");
        },
        formatNumber(v) {
            return typeof v === "number" && Number.isFinite(v) ? v.toPrecision(5) : "—";
        },
    },
    mounted() {
        this._handlers = {
            inverse_model_info: (data) => {
                this.info = data;
                if (!data.rows || this.page.selectedRow >= data.rows.length) this.page.selectedRow = 0;
            },
            inverse_posterior: (data) => {
                this.page.stats = data.stats;
                this.page.warning = data.warning;
                this.convertToBase64(data.plot)
                    .then((img) => {
                        this.page.plot = img;
                    })
                    .catch((err) => console.error(err))
                    .finally(() => {
                        this.isRunning = false;
                        this.$emit("set-loading", false);
                        this.addPageDone("inversion");
                    });
            },
            inverse_posterior_samples: (csv) => {
                this.savingSamples = false;
                downloadCsv(csv, "posterior_samples.csv");
            },
            inverse_posterior_statistics: (csv) => {
                this.savingStatistics = false;
                downloadCsv(csv, "posterior_statistics.csv");
            },
            error: () => {
                this.isRunning = false;
                this.savingSamples = false;
                this.savingStatistics = false;
            },
        };
        for (const [event, handler] of Object.entries(this._handlers)) this.socket.on(event, handler);
        this.socket.emit("inverse_model_info");
    },
    beforeUnmount() {
        for (const [event, handler] of Object.entries(this._handlers)) this.socket.off(event, handler);
    },
};
</script>

<style scoped>
.variable-inversion-page {
    max-width: 1000px;
    margin: 0 auto;
}

.content-card {
    padding: var(--spacing-lg);
}

.plot-container {
    background: white;
    padding: var(--spacing-md);
    border-radius: var(--radius);
    border: 1px solid var(--border-color);
    box-shadow: 0 4px 12px rgba(0,0,0,0.05);
    display: flex;
    justify-content: center;
    overflow: hidden;
}

.plot-img {
    max-height: 600px;
    object-fit: contain;
}

.form-control:focus, .form-select:focus {
    border-color: var(--primary);
    box-shadow: 0 0 0 3px rgba(163, 0, 54, 0.1);
}

.custom-table thead th {
    background-color: var(--secondary);
    font-size: 0.75rem;
    text-transform: uppercase;
    color: var(--text-muted);
    padding: 0.75rem;
}

.custom-table tbody td {
    padding: 0.75rem;
}

.font-monospace {
    font-family: SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace;
    font-size: 0.9em;
}

.btn-spinner {
    width: 14px;
    height: 14px;
    border-radius: 50%;
    border: 2px solid rgba(127, 127, 127, 0.35);
    border-top-color: currentColor;
    animation: btn-spin 0.7s linear infinite;
    display: inline-block;
}

@keyframes btn-spin {
    to { transform: rotate(360deg); }
}
</style>
