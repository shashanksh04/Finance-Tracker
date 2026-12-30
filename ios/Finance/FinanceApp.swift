import SwiftUI

@main
struct FinanceApp: App {
    @State private var model = AppModel()

    var body: some Scene {
        WindowGroup {
            Group {
                if model.isSignedIn { MainView() } else { SignInView() }
            }
            .environment(model)
        }
    }
}

/// Who is signed in, and what most screens share.
@Observable
final class AppModel {
    private(set) var isSignedIn = false
    private(set) var user: User?
    private(set) var accounts: [Account] = []
    private(set) var categories: [Category] = []
    /// Goes up after every change, so that open screens load again.
    private(set) var changes = 0
    @ObservationIgnored private(set) var api: API

    static let serverKey = "server"
    var currency: String { user?.currency ?? "USD" }

    init() {
        let server = UserDefaults.standard.string(forKey: Self.serverKey) ?? ""
        // The Keychain outlives a deleted app; without an address it is no use.
        let tokens = server.isEmpty ? nil : Keychain.load()
        api = API(server: server, tokens: tokens)
        isSignedIn = tokens != nil
        watch(api)
    }

    private func watch(_ api: API) {
        api.onSignedOut = { [weak self] in
            self?.isSignedIn = false
            self?.user = nil
            self?.accounts = []
            self?.categories = []
        }
    }

    /// Signs in, or creates an account when given a name.
    func signIn(server: String, email: String, password: String, name: String?) async throws {
        guard let address = API.address(server) else { throw APIError(status: 0, message: "That server address isn't valid.") }
        let new = API(server: address)
        var body: JSON = ["email": email.trimmingCharacters(in: .whitespaces), "password": password]
        if let name { body["full_name"] = name }
        try await new.authenticate(name == nil ? "/auth/login" : "/auth/register", body)
        UserDefaults.standard.set(address, forKey: Self.serverKey)
        api = new
        watch(new)
        isSignedIn = true
    }

    func loadShared() async throws {
        async let accounts: Page<Account> = api.get("/accounts/")
        async let categories: Page<Category> = api.get("/categories/")
        if user == nil { user = try await api.get("/auth/me") }
        (self.accounts, self.categories) = try await (accounts.items, categories.items)
    }

    /// Sends a change, then has every screen load again.
    func change(_ method: String, _ path: String, _ body: JSON? = nil) async throws {
        try await api.send(method, path, body)
        changes += 1
    }

    func account(_ id: String?) -> Account? { accounts.first { $0.id == id } }
    func currency(of accountId: String?) -> String { account(accountId)?.currency ?? currency }
}

/// What to show for a failed load; nothing when the screen simply went away.
func loadProblem(_ error: Error) -> String? {
    if error is CancellationError || (error as? URLError)?.code == .cancelled { return nil }
    return error.localizedDescription
}

struct MainView: View {
    var body: some View {
        TabView {
            DashboardView().tabItem { Label("Home", systemImage: "house") }
            TransactionsView().tabItem { Label("Transactions", systemImage: "list.bullet") }
            AccountsView().tabItem { Label("Accounts", systemImage: "creditcard") }
            RecurringView().tabItem { Label("Recurring", systemImage: "repeat") }
            SettingsView().tabItem { Label("Settings", systemImage: "gearshape") }
        }
    }
}

struct SignInView: View {
    @Environment(AppModel.self) private var model
    @State private var server = UserDefaults.standard.string(forKey: AppModel.serverKey) ?? ""
    @State private var name = ""
    @State private var email = ""
    @State private var password = ""
    @State private var isNew = false
    @State private var isWorking = false
    @State private var problem: String?

    private var isUnencrypted: Bool { API.address(server)?.hasPrefix("http://") == true }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("finance.example.com", text: $server)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                        .accessibilityLabel("Server address")
                } header: {
                    Text("Your server")
                } footer: {
                    Text(isUnencrypted
                         ? "This address isn't encrypted. Others on the network could read your password and data."
                         : "The address where your Finance Tracker runs.")
                }
                Section("Your account") {
                    if isNew { TextField("Name", text: $name).textContentType(.name) }
                    TextField("Email", text: $email)
                        .keyboardType(.emailAddress).textContentType(.username)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                    SecureField("Password", text: $password).textContentType(isNew ? .newPassword : .password)
                }
                Section {
                    Button(action: submit) {
                        HStack {
                            Spacer()
                            if isWorking { ProgressView() } else { Text(isNew ? "Create account" : "Sign in").bold() }
                            Spacer()
                        }
                    }
                    .disabled(isWorking || server.isEmpty || email.isEmpty || password.isEmpty || (isNew && name.isEmpty))
                    Button(isNew ? "I already have an account" : "Create a new account") { isNew.toggle() }
                        .frame(maxWidth: .infinity)
                }
            }
            .navigationTitle("Finance")
            .problemAlert($problem)
        }
    }

    private func submit() {
        isWorking = true
        Task {
            do {
                try await model.signIn(server: server, email: email, password: password, name: isNew ? name : nil)
            } catch {
                problem = error.localizedDescription
            }
            isWorking = false
        }
    }
}

struct SettingsView: View {
    @Environment(AppModel.self) private var model
    @State private var confirmsSignOut = false

    var body: some View {
        NavigationStack {
            Form {
                Section("Signed in as") {
                    if let user = model.user {
                        LabeledContent("Name", value: user.fullName)
                        LabeledContent("Email", value: user.email)
                        LabeledContent("Currency", value: user.currency)
                    }
                    LabeledContent("Server", value: model.api.server)
                }
                Section {
                    Text("Budgets, bills, goals, analysis and the copilot are in the web app for now.")
                        .foregroundStyle(.secondary)
                    if let url = URL(string: model.api.server) { Link("Open the web app", destination: url) }
                }
                Button("Sign out", role: .destructive) { confirmsSignOut = true }
                    .confirmationDialog("Sign out of Finance?", isPresented: $confirmsSignOut, titleVisibility: .visible) {
                        Button("Sign out", role: .destructive) { Task { await model.api.signOut() } }
                    }
            }
            .navigationTitle("Settings")
        }
    }
}
