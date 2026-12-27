import './App.css'

// Replace with the exact filename from your public/ folder (check index.html)
const logoSrc = '/logo.png'

function App() {
  return (
    <div className="website">

      {/* Navigation */}
      <nav className="navbar">
        <a href="#" className="logo">
          <img src={logoSrc} alt="LiveSub logo" className="logo-icon" />
          LiveSub
        </a>

        <div className="nav-links">
          <a href="#features">Features</a>
          <a href="#how-it-works">How it works</a>
          <a href="#download">Download</a>
          <a href="https://github.com/singamraosaiprabhas/livesub">
            GitHub ↗
          </a>
        </div>

        <a className="nav-button" href="#download">
          Download for Windows ↓
        </a>
      </nav>

      {/* Announcement */}
      <div className="announcement">
        ✨ LiveSub v1.0.0 is now available.
        <a href="https://github.com/singamraosaiprabhas/livesub/releases/latest/download/LiveSub-Setup-v1.0.exe" className="announcement-link">
          Download now →
        </a>
      </div>

      {/* Hero */}
      <main>
        <section className="hero">
          <div className="hero-tag">
            REAL-TIME TRANSLATED SUBTITLES
          </div>

          <h1>
            Understand Every Word.
            <span> In Every Language.</span>
          </h1>

          <p className="hero-description">
            Break language barriers with LiveSub.
            Get real-time translated subtitles while
            watching videos, attending meetings, or
            listening to audio.
          </p>

          <div className="hero-buttons">
            <a href="#download" className="primary-button">
              Download for Windows ↓
            </a>

            <a
              href="https://github.com/singamraosaiprabhas/livesub"
              className="secondary-button"
            >
              Explore GitHub ↗
            </a>
          </div>

          <p className="hero-note">
            Windows 64-bit · Version 1.0.0
          </p>
        </section>

        {/* Application Preview */}
        <section className="preview-section">
          <div className="preview-window">
            <div className="window-header">
              <div className="window-dots">
                <span></span>
                <span></span>
                <span></span>
              </div>
              <span>LiveSub — Application Preview</span>
            </div>

            <div className="app-preview">
              <div className="preview-title">
                <img src={logoSrc} alt="LiveSub logo" className="preview-logo" />
                <h2>LiveSub</h2>
                <span className="live-indicator">● LIVE</span>
              </div>

              <div className="preview-controls">
                <div>
                  <label>Audio</label>
                  <strong>Hindi</strong>
                </div>

                <div>
                  <label>Subtitles</label>
                  <strong>English</strong>
                </div>

                <div>
                  <label>Translation</label>
                  <strong>Deepgram Fast</strong>
                </div>
              </div>

              <div className="subtitle-display">
                <span>LIVE TRANSLATION</span>
                <h3>
                  Welcome to LiveSub.
                  Understand every word, in real time.
                </h3>
              </div>

              <div className="preview-footer">
                REAL-TIME AUDIO PROCESSING
                <span>● Connected</span>
              </div>
            </div>
          </div>
        </section>

        {/* Features */}
        <section className="features-section" id="features">
          <div className="section-heading">
            <span>WHAT MAKES LIVESUB DIFFERENT</span>
            <h2>Everything you need to understand.</h2>
            <p>
              Simple controls. Powerful translation.
              A smoother way to understand audio.
            </p>
          </div>

          <div className="feature-grid">
            <article className="feature-card">
              <div className="feature-icon">🌐</div>
              <h3>Language Selection</h3>
              <p>
                Choose your audio language and
                preferred subtitle language.
              </p>
            </article>

            <article className="feature-card">
              <div className="feature-icon">⚡</div>
              <h3>Fast Translation</h3>
              <p>
                Powered by Deepgram Fast for
                responsive translation.
              </p>
            </article>

            <article className="feature-card">
              <div className="feature-icon">🖥️</div>
              <h3>Fullscreen Mode</h3>
              <p>
                Display translated subtitles
                comfortably on your screen.
              </p>
            </article>

            <article className="feature-card">
              <div className="feature-icon">Aa</div>
              <h3>Custom Typography</h3>
              <p>
                Adjust subtitle font size
                according to your preference.
              </p>
            </article>

            <article className="feature-card">
              <div className="feature-icon">🎧</div>
              <h3>Audio Processing</h3>
              <p>
                Convert audio into text and
                translate it in real time.
              </p>
            </article>

            <article className="feature-card">
              <div className="feature-icon">🔑</div>
              <h3>API Integration</h3>
              <p>
                Configure your API key and
                manage your application access.
              </p>
            </article>
          </div>
        </section>

        {/* How it works */}
        <section className="how-section" id="how-it-works">
          <div className="section-heading">
            <span>GET STARTED</span>
            <h2>Three simple steps.</h2>
          </div>

          <div className="steps">
            <div className="step">
              <span>01</span>
              <h3>Download</h3>
              <p>Install LiveSub on your Windows computer.</p>
            </div>

            <div className="step">
              <span>02</span>
              <h3>Configure</h3>
              <p>Select your audio and subtitle languages.</p>
            </div>

            <div className="step">
              <span>03</span>
              <h3>Start translating</h3>
              <p>Turn on LiveSub and enjoy translated subtitles.</p>
            </div>
          </div>
        </section>

        {/* Download */}
        <section className="download-section" id="download">
          <div className="section-heading">
            <span>GET LIVESUB</span>
            <h2>Ready to understand more?</h2>
            <p>
              Download LiveSub and experience real-time
              translated subtitles.
            </p>
          </div>

          <div className="download-card">
            <div className="download-card-top">
              <div className="windows-icon">⊞</div>
              <div>
                <h3>LiveSub for Windows</h3>
                <p>Windows 64-bit · Installer</p>
              </div>
            </div>

            <a
              href="https://github.com/singamraosaiprabhas/livesub/releases/latest/download/LiveSub-Setup-v1.0.exe"
              className="download-button"
            >
              Download LiveSub v1.0.0
              <span>↓</span>
            </a>

            <div className="download-info">
              <span>Version 1.0.0</span>
              <span>211 MB</span>
              <span>Windows x64</span>
            </div>

            <p className="download-note">
              Download the installer from the official
              GitHub Releases page.
            </p>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="footer">
        <div className="footer-top">
          <a href="#" className="logo">
            <img src={logoSrc} alt="LiveSub logo" className="logo-icon" />
            LiveSub
          </a>

          <div className="footer-links">
            <a href="#features">Features</a>
            <a href="#download">Download</a>
            <a href="https://github.com/singamraosaiprabhas/livesub">
              GitHub
            </a>
          </div>
        </div>

        <div className="footer-bottom">
          <span>© 2026 LiveSub. All rights reserved.</span>
          <span>Built to break language barriers.</span>
        </div>
      </footer>

    </div>
  )
}

export default App