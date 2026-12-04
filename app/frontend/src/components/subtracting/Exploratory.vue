<template>
    <div class="exploratory-page container-fluid px-0">
        <div class="logo-section mb-4">
            <LogoLine
                :logos="[
                    { src: '/logos/sztaki_logo.svg', alt: 'Sztaki Logo' },
                    { src: '/logos/hs_logo.png', alt: 'HS Logo' },
                ]"
            />
        </div>

        <BackButton :prevPage="mode === 'mosaic' ? 'sample' : 'variables'" :changePage="changePage" />

        <div class="card-pro content-card mb-4 mt-4">
            <div class="d-flex align-items-center mb-4 pb-2 border-bottom">
                <i class="bi bi-graph-up-arrow fs-4 me-2 text-primary"></i>
                <h2 class="h4 mb-0">Correlation Analysis</h2>
            </div>
            
            <div class="row align-items-center mb-4">
                <div class="col-md-6">
                    <label class="form-label fw-bold">Analysis Mode</label>
                    <div class="d-flex gap-2">
                        <select v-model="plot_mode" class="form-select" @change="requestPlot">
                            <option value="input-output">Features vs QoI</option>
                            <option value="input-input">Features vs Features</option>
                            <option value="output-output">QoI vs QoI</option>
                        </select>
                    </div>
                    <p class="text-muted small mt-2">
                        Visualize linear correlations between different sets of parameters and outputs.
                    </p>
                </div>
            </div>

            <!-- QoI selection for modal QoIs (f.<mode>, S.<mode>.<node>.<axis>) -->
            <div v-if="qoiInfo && qoiInfo.modal" class="mb-4">
                <label class="form-label fw-bold d-flex align-items-center gap-1">
                    QoI Selection
                    <Tooltip :content="'<p>Choose which part of the QoI the correlation and scatter plots show. Mode shapes always include every node.</p>'" />
                </label>

                <div class="row g-4">
                    <div class="col-md-4">
                        <div class="selection-box border rounded p-3 bg-white h-100">
                            <div class="d-flex justify-content-between align-items-center mb-3">
                                <span class="fw-bold">Modes</span>
                                <div class="btn-group btn-group-sm">
                                    <button class="btn btn-outline-secondary py-0 px-2" @click="filter.modes = [...qoiInfo.modes]">All</button>
                                    <button class="btn btn-outline-secondary py-0 px-2" @click="filter.modes = []">None</button>
                                </div>
                            </div>
                            <div class="scroll-area">
                                <div v-for="m in qoiInfo.modes" :key="'mode-' + m" class="custom-check">
                                    <input :id="'qoi-mode-' + m" type="checkbox" :value="m" v-model="filter.modes" />
                                    <label :for="'qoi-mode-' + m">Mode {{ m }}</label>
                                </div>
                            </div>
                        </div>
                    </div>

                    <div class="col-md-4">
                        <div class="selection-box border rounded p-3 bg-white h-100">
                            <div class="d-flex justify-content-between align-items-center mb-3">
                                <span class="fw-bold">Include</span>
                            </div>
                            <div v-if="qoiInfo.has_frequencies" class="custom-check">
                                <input id="qoi-freq" type="checkbox" v-model="filter.includeFrequencies" />
                                <label for="qoi-freq">Frequencies</label>
                            </div>
                            <div v-if="qoiInfo.has_mode_shapes" class="custom-check">
                                <input id="qoi-shapes" type="checkbox" v-model="filter.includeModeShapes" />
                                <label for="qoi-shapes">Mode shapes ({{ qoiInfo.nodes.length }} nodes)</label>
                            </div>
                        </div>
                    </div>

                    <div v-if="qoiInfo.has_mode_shapes" class="col-md-4">
                        <div class="selection-box border rounded p-3 bg-white h-100" :class="{ 'is-disabled': !filter.includeModeShapes }">
                            <div class="d-flex justify-content-between align-items-center mb-3">
                                <span class="fw-bold">Mode-Shape Directions</span>
                            </div>
                            <div v-for="d in qoiInfo.directions" :key="'dir-' + d" class="custom-check">
                                <input :id="'qoi-dir-' + d" type="checkbox" :value="d" v-model="filter.directions" :disabled="!filter.includeModeShapes" />
                                <label :for="'qoi-dir-' + d">{{ d }}</label>
                            </div>
                        </div>
                    </div>
                </div>

                <p v-if="!selectedQoi.length" class="small text-danger mt-2 mb-0">
                    The selection is empty: pick at least one mode and frequencies or a mode-shape direction.
                </p>
                <p v-else class="text-muted small mt-2 mb-0">
                    {{ selectedQoi.length }} of {{ allQoi.length }} QoIs selected<template v-if="plot_mode === 'input-input'">; not used for Features vs Features</template>.
                </p>
            </div>

            <div v-if="plot" class="plot-container">
                <img class="img-fluid plot-img" :src="plot" alt="Exploratory Plot" />
            </div>
            <div v-else class="plot-placeholder">
                <div class="spinner-border text-primary" role="status">
                    <span class="visually-hidden">Loading...</span>
                </div>
                <p class="mt-2 text-muted">Generating correlation plot...</p>
            </div>
        </div>

        <div class="card-pro content-card mb-4">
            <div class="d-flex align-items-center mb-4 pb-2 border-bottom">
                <i class="bi bi-dot-circle fs-4 me-2 text-primary"></i>
                <h2 class="h4 mb-0">Paired Scatter Analysis</h2>
            </div>

            <div class="row g-3 mb-4">
                <div class="col-md-4">
                    <label class="form-label fw-bold">X-Axis (Parameter/QoI)</label>
                    <select v-model="param1" class="form-select">
                        <optgroup label="Variables">
                            <option v-for="variable in variablePage.data.variables" :key="'p1-'+variable.name" :value="variable.name">
                                {{ variable.name }}
                            </option>
                        </optgroup>
                        <optgroup label="QoI" v-if="variablePage.qoiTable">
                            <option v-for="param in selectedQoi" :key="'q1-'+param" :value="param">
                                {{ param }}
                            </option>
                        </optgroup>
                    </select>
                </div>
                <div class="col-md-4">
                    <label class="form-label fw-bold">Y-Axis (Parameter/QoI)</label>
                    <select v-model="param2" class="form-select">
                        <optgroup label="Variables">
                            <option v-for="variable in variablePage.data.variables" :key="'p2-'+variable.name" :value="variable.name">
                                {{ variable.name }}
                            </option>
                        </optgroup>
                        <optgroup label="QoI" v-if="variablePage.qoiTable">
                            <option v-for="param in selectedQoi" :key="'q2-'+param" :value="param">
                                {{ param }}
                            </option>
                        </optgroup>
                    </select>
                </div>
                <div class="col-md-4">
                    <label class="form-label fw-bold">Color by (Optional)</label>
                    <select v-model="colorBy" class="form-select">
                        <option value="">None</option>
                        <optgroup label="Variables">
                            <option v-for="variable in variablePage.data.variables" :key="'pc-'+variable.name" :value="variable.name">
                                {{ variable.name }}
                            </option>
                        </optgroup>
                        <optgroup label="QoI" v-if="variablePage.qoiTable">
                            <option v-for="param in selectedQoi" :key="'qc-'+param" :value="param">
                                {{ param }}
                            </option>
                        </optgroup>
                    </select>
                </div>
            </div>

            <div class="d-flex justify-content-center mb-4">
                <button
                    class="btn-pro px-5"
                    :disabled="!param1 || !param2"
                    @click="socket.emit('exploratory_plot_scatter', { param1, param2, hue: colorBy })"
                >
                    <i class="bi bi-play-fill"></i> Generate Scatter Plot
                </button>
            </div>

            <div v-if="plot_scatter" class="plot-container">
                <img class="img-fluid plot-img" :src="plot_scatter" alt="Scatter Plot" />
            </div>
            <div v-else-if="param1 && param2" class="plot-placeholder bg-light">
                <p class="text-muted mb-0">Select parameters and click "Generate" to visualize relationships.</p>
            </div>
        </div>

        <NextButton :nextPage="'surrogate'" :available="true" :changePage="changePage" />
    </div>
</template>

<script>
import NextButton from "../NextButton.vue";
import BackButton from "../BackButton.vue";
import LogoLine from "../LogoLine.vue";
import Tooltip from "../Tooltip.vue";

export default {
    components: {
        NextButton,
        BackButton,
        LogoLine,
        Tooltip,
    },
    props: {
        mode: { type: String, default: "" },
        variablePage: { type: Object, required: true },
        socket: { type: Object, required: true },
        convertToBase64: { type: Function, required: true },
        changePage: { type: Function, required: true },
    },
    data() {
        return {
            plot_mode: "input-output",
            param1: null,
            param2: null,
            colorBy: "",
            plot: null,
            plot_scatter: null,
            // { modal, modes, has_frequencies, has_mode_shapes, nodes, directions } from the server
            qoiInfo: null,
            filter: { modes: [], includeFrequencies: true, includeModeShapes: true, directions: [] },
        };
    },
    computed: {
        allQoi() {
            return Object.keys(this.variablePage.qoiTable || {});
        },
        // QoI names in the current selection; the same rule filtered_QoI applies on the server.
        selectedQoi() {
            if (!this.qoiInfo?.modal) return this.allQoi;
            const { modes, includeFrequencies, includeModeShapes, directions } = this.filter;
            return this.allQoi.filter((name) => {
                const freq = /^f\.(\d+)$/.exec(name);
                if (freq) return includeFrequencies && modes.includes(Number(freq[1]));
                const shape = /^S\.(\d+)\.(\d+)\.([xyz])$/.exec(name);
                return !!shape && includeModeShapes && modes.includes(Number(shape[1])) && directions.includes(shape[3]);
            });
        },
    },
    watch: {
        filter: {
            handler() {
                // Debounced, so ticking several boxes renders one plot.
                clearTimeout(this._filterTimer);
                this._filterTimer = setTimeout(() => {
                    if (this.plot_mode !== "input-input") this.requestPlot();
                }, 400);
            },
            deep: true,
        },
    },
    methods: {
        requestPlot() {
            const payload = { mode: this.plot_mode };
            if (this.qoiInfo?.modal) {
                if (!this.selectedQoi.length && this.plot_mode !== "input-input") return;
                payload.qoiFilter = this.filter;
            }
            this.socket.emit("exploratory_plot", payload);
        },
    },
    mounted() {
        this.socket.on("exploratory_plot", (data) => {
            this.convertToBase64(data)
                .then((base64Image) => { this.plot = base64Image; })
                .catch((err) => console.error(err));
        });
        this.socket.on("exploratory_plot_scatter", (data) => {
            this.convertToBase64(data)
                .then((base64Image) => { this.plot_scatter = base64Image; })
                .catch((err) => console.error(err));
        });
        // The first plot waits for the QoI structure, so a modal QoI is plotted with the selection.
        this.socket.on("qoi_structure", (info) => {
            this.qoiInfo = info;
            if (info.modal) {
                // Start with everything selected (= the unfiltered QoI); the filter watcher draws the first plot.
                this.filter = {
                    modes: [...info.modes],
                    includeFrequencies: info.has_frequencies,
                    includeModeShapes: info.has_mode_shapes,
                    directions: [...info.directions],
                };
            } else {
                this.requestPlot();
            }
        });

        // socket.io buffers emits until connected, so no need to check connected state
        this.socket.emit("qoi_structure");
    },
    beforeUnmount() {
        clearTimeout(this._filterTimer);
        this.socket.off("exploratory_plot");
        this.socket.off("exploratory_plot_scatter");
        this.socket.off("qoi_structure");
    }
};
</script>

<style scoped>
.exploratory-page {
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

.plot-placeholder {
    height: 300px;
    border: 2px dashed var(--border-color);
    border-radius: var(--radius);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
}

.form-select:focus {
    border-color: var(--primary);
    box-shadow: 0 0 0 3px rgba(163, 0, 54, 0.1);
}

optgroup {
    font-weight: 700;
    color: var(--primary);
}

/* Selection boxes, as on the training page */
.scroll-area {
    max-height: 250px;
    overflow-y: auto;
    padding-right: 5px;
}

.custom-check {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 0.4rem 0.75rem;
    border-radius: 6px;
    transition: background 0.2s ease;
    cursor: pointer;
}

.custom-check:hover {
    background-color: var(--secondary);
}

.custom-check input {
    margin: 0;
    cursor: pointer;
    width: 1.1rem;
    height: 1.1rem;
    accent-color: var(--primary);
}

.custom-check label {
    margin: 0;
    cursor: pointer;
    font-size: 0.9rem;
    color: var(--text-main);
    flex-grow: 1;
}

.selection-box.is-disabled {
    opacity: 0.5;
}

.selection-box.is-disabled .custom-check,
.selection-box.is-disabled .custom-check input,
.selection-box.is-disabled .custom-check label {
    cursor: not-allowed;
}
</style>
