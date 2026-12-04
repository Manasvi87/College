function App() {
  return (
    <div className="min-h-screen bg-[#070b19] text-white">
      {/* Background */}
      <div className="fixed inset-0 -z-0 overflow-hidden">
        <div className="absolute -top-40 left-1/4 h-[500px] w-[500px] rounded-full bg-blue-600/20 blur-[140px]" />
        <div className="absolute right-0 top-1/3 h-[400px] w-[400px] rounded-full bg-purple-600/15 blur-[130px]" />
        <div className="absolute bottom-0 left-0 h-[400px] w-[400px] rounded-full bg-cyan-500/10 blur-[120px]" />
      </div>

      {/* Navbar */}
      <nav className="relative z-10 border-b border-white/10 bg-white/[0.03] backdrop-blur-xl">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-5">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-indigo-600 text-xl font-bold shadow-lg shadow-blue-500/20">
              B
            </div>

            <div>
              <h1 className="text-lg font-bold tracking-wide">
                Brilliance Academy
              </h1>
              <p className="text-xs tracking-[0.2em] text-blue-300">
                LEARN · GROW · EXCEL
              </p>
            </div>
          </div>

          <div className="hidden items-center gap-8 text-sm text-gray-300 md:flex">
            <a href="#" className="transition hover:text-white">
              Home
            </a>
            <a href="#" className="transition hover:text-white">
              Academics
            </a>
            <a href="#" className="transition hover:text-white">
              About
            </a>
            <a href="#" className="transition hover:text-white">
              Contact
            </a>
          </div>

          <button className="rounded-xl border border-blue-400/30 bg-blue-500/10 px-5 py-2.5 text-sm font-medium text-blue-200 transition hover:bg-blue-500/20">
            Student Login →
          </button>
        </div>
      </nav>

      {/* Hero */}
      <main className="relative z-10 mx-auto max-w-7xl px-6">
        <section className="grid min-h-[600px] items-center gap-12 py-20 lg:grid-cols-2">
          <div>
            <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-blue-400/20 bg-blue-500/10 px-4 py-2 text-sm text-blue-300">
              ✦ Welcome to a world of endless possibilities
            </div>

            <h1 className="text-5xl font-bold leading-tight tracking-tight sm:text-6xl lg:text-7xl">
              Your future
              <br />
              begins <span className="bg-gradient-to-r from-blue-400 via-cyan-300 to-purple-400 bg-clip-text text-transparent">here.</span>
            </h1>

            <p className="mt-6 max-w-xl text-lg leading-8 text-gray-400">
              Discover knowledge, unlock your potential, and shape the future.
              Welcome to Brilliance Academy — where ambition meets opportunity.
            </p>

            <div className="mt-9 flex flex-wrap gap-4">
              <button className="rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-7 py-3.5 font-medium shadow-lg shadow-blue-600/20 transition hover:scale-[1.02] hover:shadow-blue-600/40">
                Explore Academics →
              </button>

              <button className="rounded-xl border border-white/15 bg-white/[0.04] px-7 py-3.5 font-medium text-gray-200 backdrop-blur-md transition hover:bg-white/10">
                Discover Our College
              </button>
            </div>

            <div className="mt-12 flex flex-wrap gap-8">
              <div>
                <p className="text-2xl font-bold">UG & PG</p>
                <p className="mt-1 text-sm text-gray-500">Degree programmes</p>
              </div>

              <div className="h-12 w-px bg-white/10" />

              <div>
                <p className="text-2xl font-bold">Excellence</p>
                <p className="mt-1 text-sm text-gray-500">Our commitment</p>
              </div>

              <div className="h-12 w-px bg-white/10" />

              <div>
                <p className="text-2xl font-bold">Your Future</p>
                <p className="mt-1 text-sm text-gray-500">Our mission</p>
              </div>
            </div>
          </div>

          {/* Hero visual */}
          <div className="relative mx-auto w-full max-w-lg">
            <div className="absolute inset-0 rounded-[40px] bg-gradient-to-br from-blue-500/20 to-purple-500/20 blur-2xl" />

            <div className="relative rounded-[32px] border border-white/10 bg-white/[0.04] p-5 shadow-2xl backdrop-blur-2xl">
              <div className="rounded-2xl border border-white/10 bg-gradient-to-br from-[#111a35] to-[#0b1022] p-8">
                <div className="flex items-center justify-between">
                  <span className="text-sm text-gray-400">CAMPUS LIFE</span>
                  <span className="rounded-full bg-emerald-400/10 px-3 py-1 text-xs text-emerald-300">
                    ● Inspiring
                  </span>
                </div>

                <div className="my-12 text-center">
                  <div className="mx-auto flex h-32 w-32 items-center justify-center rounded-full border border-blue-400/20 bg-gradient-to-br from-blue-500/20 to-purple-500/20 text-6xl shadow-[0_0_60px_rgba(59,130,246,0.15)]">
                    🎓
                  </div>

                  <h2 className="mt-7 text-3xl font-bold">
                    Think. Discover.
                    <br />
                    Become.
                  </h2>

                  <p className="mt-4 text-sm leading-6 text-gray-400">
                    A place to learn beyond classrooms
                    <br />
                    and build a brighter tomorrow.
                  </p>
                </div>

                <div className="grid grid-cols-3 gap-3">
                  {["Knowledge", "Innovation", "Community"].map((item) => (
                    <div
                      key={item}
                      className="rounded-xl border border-white/5 bg-white/[0.04] px-3 py-4 text-center text-xs text-gray-300"
                    >
                      ✦ {item}
                    </div>
                  ))}
                </div>
              </div>

              <div className="mt-4 rounded-2xl border border-white/10 bg-white/[0.04] p-4">
                <p className="text-sm font-medium">A new chapter starts here</p>
                <p className="mt-1 text-xs text-gray-500">
                  Your journey. Your goals. Your brilliance.
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* Quick Access */}
        <section className="pb-20">
          <div className="mb-8">
            <p className="text-sm font-medium tracking-[0.2em] text-blue-400">
              QUICK ACCESS
            </p>
            <h2 className="mt-2 text-3xl font-bold">Explore your campus</h2>
            <p className="mt-3 text-gray-400">
              Everything you need, all in one place.
            </p>
          </div>

          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {[
              {
                icon: "📚",
                title: "Academics",
                desc: "Explore undergraduate and postgraduate programmes.",
              },
              {
                icon: "📝",
                title: "Admissions",
                desc: "Learn about admission procedures and eligibility.",
              },
              {
                icon: "🏛️",
                title: "Campus",
                desc: "Discover facilities, events, and campus life.",
              },
              {
                icon: "💻",
                title: "Student Portal",
                desc: "Access your personal academic dashboard.",
              },
            ].map((card) => (
              <div
                key={card.title}
                className="group rounded-2xl border border-white/10 bg-white/[0.035] p-6 backdrop-blur-xl transition duration-300 hover:-translate-y-1 hover:border-blue-400/30 hover:bg-white/[0.06]"
              >
                <div className="flex h-12 w-12 items-center justify-center rounded-xl border border-white/10 bg-white/[0.05] text-2xl">
                  {card.icon}
                </div>

                <h3 className="mt-5 text-lg font-semibold">{card.title}</h3>

                <p className="mt-2 min-h-[48px] text-sm leading-6 text-gray-400">
                  {card.desc}
                </p>

                <a
                  href="#"
                  className="mt-5 inline-block text-sm font-medium text-blue-400 transition group-hover:text-blue-300"
                >
                  Explore →
                </a>
              </div>
            ))}
          </div>
        </section>

        {/* Footer */}
        <footer className="border-t border-white/10 py-8 text-center text-sm text-gray-500">
          <p>© 2026 Brilliance Academy. All rights reserved.</p>
          <p className="mt-2">Designed for learning. Built for the future.</p>
        </footer>
      </main>
    </div>
  )
}

export default App