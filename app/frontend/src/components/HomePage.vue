<template>
    <div class="home-page">
        <div class="header-section mb-5">
            <h1 class="display-5 fw-bold">Select Analysis Mode</h1>
            <p class="lead text-muted">Choose a specialized module to begin your digital twinning and resilience assessment.</p>
        </div>

        <div class="modes-grid">
            <div class="mode-card" @click="selectMode('subtracting')">
                <div class="card-content">
                    <h3>Weather Effect Modeling</h3>
                    <p>Construct purely data-driven models directly from input-output measurements. Isolate effects like temperature variations and assess output sensitivities.</p>
                    <button class="btn-pro mt-auto">Start Module</button>
                </div>
            </div>

            <div class="mode-card" @click="selectMode('surrogate')">
                <div class="card-content">
                    <h3>Model Calibration — MCMC (Surrogate-Based)</h3>
                    <p>Create calibrated digital twins by replacing physics-based simulations with surrogate models. Perform UQ, sensitivity analysis, and Bayesian inference.</p>
                    <button class="btn-pro mt-auto">Start Module</button>
                </div>
            </div>

            <div class="mode-card" @click="selectMode('inverse')">
                <div class="card-content">
                    <h3>Model Calibration — Direct Inversion (Regression-Based)</h3>
                    <p>Analyze building resilience by evaluate both local and global vulnerabilities through linear and non linear static analyses using AI-based inverse modeling.</p>
                    <button class="btn-pro mt-auto">Start Module</button>
                </div>
            </div>

            <div class="mode-card" @click="selectMode('multiModel')">
                <div class="card-content">
                    <h3>Multi-infrastructure Updating</h3>
                    <p>Enable parameter identification across multiple models with shared input parameters. Perform joint Bayesian updates for improved consistency and reliability.</p>
                    <button class="btn-pro mt-auto">Start Module</button>
                </div>
            </div>

            <div class="mode-card" @click="selectMode('mosaic')">
                <div class="card-content">
                    <h3>MOSAIC Surrogate Modeling</h3>
                    <p>Train classification-based data-driven models over frequency and eigenvector degrees-of-approximation, then calibrate them against measurements.</p>
                    <button class="btn-pro mt-auto">Start Module</button>
                </div>
            </div>
            <div class="mode-card" @click="selectMode('climate')">
                <div class="card-content">
                    <h3>Climate Resilience Analysis</h3>
                    <p>Assess the vulnerability of buildings to climate hazards by analyzing exposure and sensitivity under different scenarios.</p>
                    <button class="btn-pro mt-auto">Start Module</button>
                </div>
            </div>
        </div>

        <footer class="funding-note">
            <p>
                This work was carried out within the PRODIGI project (AI-assisted Probabilistic Digital Twins for Reliable and Transferable Infrastructure Monitoring), which is part of the dtec.bw project “Digitisation of infrastructure structures for structural monitoring: Structural Health Monitoring” (SHM). The SHM project is funded by the Centre for Digitalisation and Technology Research of the Bundeswehr Universities (dtec.bw), financed by the European Union – NextGenerationEU.
            </p>
        </footer>
    </div>
</template>

<script>
export default {
    props: {
        mode: {
            type: String,
            required: true,
        },
        activePage: {
            type: String,
            required: true,
        },
        socket: {
            type: Object,
            required: true,
        },
    },
    methods: {
        selectMode(mode) {
            this.$emit("update-mode", mode);
        },
    },
};
</script>

<style scoped>
.home-page {
    max-width: 1200px;
    margin: 0 auto;
}

.modes-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(350px, 1fr));
    gap: var(--spacing-lg);
}

.mode-card {
    background: white;
    border: 1px solid var(--border-color);
    border-radius: var(--radius);
    padding: var(--spacing-lg);
    cursor: pointer;
    transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
    display: flex;
    flex-direction: column;
    box-shadow: 0 4px 6px rgba(0, 0, 0, 0.02);
}

.mode-card:hover {
    transform: translateY(-5px);
    box-shadow: 0 12px 20px rgba(0, 0, 0, 0.08);
    border-color: var(--primary);
}

.mode-card h3 {
    font-size: 1.25rem;
    margin-bottom: var(--spacing-md);
    color: var(--primary);
}

.mode-card p {
    color: var(--text-muted);
    font-size: 0.95rem;
    line-height: 1.5;
    margin-bottom: var(--spacing-lg);
}

.card-content {
    display: flex;
    flex-direction: column;
    height: 100%;
}

.header-section {
    border-bottom: 2px solid var(--secondary);
    padding-bottom: var(--spacing-md);
}

.funding-note {
    margin-top: var(--spacing-lg);
    padding-top: var(--spacing-md);
    border-top: 1px solid var(--border-color);
}

.funding-note p {
    color: var(--text-muted);
    font-size: 0.85rem;
    line-height: 1.5;
    margin: 0;
}
</style>
