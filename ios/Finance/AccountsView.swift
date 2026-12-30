import SwiftUI

struct AccountsView: View {
    private enum Sheet: Identifiable {
        case add, edit(Account), pay(Account), statement(Account)
        var id: String {
            switch self {
            case .add: "add"
            case .edit(let a): "edit" + a.id
            case .pay(let a): "pay" + a.id
            case .statement(let a): "statement" + a.id
            }
        }
    }

    @Environment(AppModel.self) private var model
    @State private var sheet: Sheet?
    @State private var deleting: Account?
    @State private var isLoaded = false
    @State private var problem: String?
    @State private var failure: String?

    var body: some View {
        NavigationStack {
            Loaded(value: isLoaded || !model.accounts.isEmpty ? model.accounts : nil, problem: problem, retry: load) { accounts in
                List {
                    ForEach(accounts) { account in
                        Section { row(account) }
                    }
                }
                .refreshable { await load() }
                .overlay {
                    if accounts.isEmpty { ContentUnavailableView("No accounts yet", systemImage: "creditcard", description: Text("Tap + to add one.")) }
                }
            }
            .navigationTitle("Accounts")
            .toolbar { Button("Add account", systemImage: "plus") { sheet = .add } }
            .sheet(item: $sheet) {
                switch $0 {
                case .add: AccountForm(existing: nil, currency: model.currency)
                case .edit(let account): AccountForm(existing: account, currency: account.currency)
                case .pay(let account): PayForm(account: account, sources: sources(for: account))
                case .statement(let account): if let statement = account.statement { StatementForm(account: account, statement: statement) }
                }
            }
            .confirmationDialog("Delete \(deleting?.name ?? "")?", isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } }), titleVisibility: .visible, presenting: deleting) { account in
                Button("Delete account", role: .destructive) { delete(account) }
            } message: { _ in
                Text("Its transactions and recurring payments are deleted too. Transfers with your other accounts stay.")
            }
            .problemAlert($failure)
        }
        .task(id: model.changes) { await load() }
    }

    private func load() async {
        do {
            try await model.loadShared()
            isLoaded = true
            problem = nil
        } catch {
            if let text = loadProblem(error) { problem = text }
        }
    }

    private func delete(_ account: Account) {
        Task {
            do { try await model.change("DELETE", "/accounts/\(account.id)") } catch { failure = error.localizedDescription }
        }
    }

    private func sources(for account: Account) -> [Account] {
        model.accounts.filter { !$0.isDebt && $0.currency == account.currency }
    }

    @ViewBuilder private func row(_ account: Account) -> some View {
        let money = { (n: Decimal) in n.money(account.currency) }
        HStack {
            Label {
                VStack(alignment: .leading) {
                    Text(account.name).font(.headline)
                    Text(account.type.capitalized).font(.caption).foregroundStyle(.secondary)
                }
            } icon: { Image(systemName: Account.icon(account.type)) }
            Spacer()
            Text(money(account.balance)).font(.title3.bold())
            Menu("Options for \(account.name)", systemImage: "ellipsis.circle") {
                Button("Edit account", systemImage: "pencil") { sheet = .edit(account) }
                if account.statement != nil { Button("Edit statement", systemImage: "doc.text") { sheet = .statement(account) } }
                Button("Delete", systemImage: "trash", role: .destructive) { deleting = account }
            }
            .labelStyle(.iconOnly)
        }
        if let limit = account.creditLimit, limit > 0 {
            let used = max(0, -account.balance)
            Meter(title: "Credit limit",
                  value: used > limit ? "\(money(used - limit)) over" : "\(money(limit + account.balance)) left of \(money(limit))",
                  percent: used / limit * 100, isOver: used > limit)
        }
        if let statement = account.statement {
            if statement.amountDue > 0 {
                let days = Day.daysUntil(statement.dueDate)
                LabeledContent {
                    Text(money(statement.amountDue)).bold().foregroundStyle(days <= 3 ? .red : .primary)
                } label: {
                    Text("\(days < 0 ? "Was due" : "Due") \(Day.label(statement.dueDate))")
                    Text(statement.minDue > 0 ? "Minimum \(money(statement.minDue))\(statement.isEntered ? "" : " (estimate)")" : "Minimum payment made")
                }
            } else {
                Label(statement.balance > 0 ? "Statement paid" : "Nothing due", systemImage: "checkmark.circle").foregroundStyle(.green)
            }
        } else if account.type == "credit" {
            Text(account.statementDay == nil ? "Set the statement day in Edit account to see what's due." : "The amount due will show after the next statement closes.")
                .font(.footnote).foregroundStyle(.secondary)
        }
        if account.isDebt {
            Button("Record a payment", systemImage: "arrow.left.arrow.right") { sheet = .pay(account) }
        }
    }
}

struct AccountForm: View {
    @Environment(AppModel.self) private var model
    let existing: Account?
    @State private var name: String
    @State private var type: String
    @State private var currency: String
    @State private var balance: String
    @State private var limit: String
    @State private var statementDay: Int
    @State private var dueDays: Int
    @State private var minimum: String

    init(existing: Account?, currency: String) {
        self.existing = existing
        let debt = existing?.isDebt ?? false
        _name = State(initialValue: existing?.name ?? "")
        _type = State(initialValue: existing?.type ?? "checking")
        _currency = State(initialValue: currency)
        _balance = State(initialValue: existing.map { (debt ? -$0.balance : $0.balance).fieldText } ?? "")
        _limit = State(initialValue: existing?.creditLimit?.fieldText ?? "")
        _statementDay = State(initialValue: existing?.statementDay ?? 0)
        _dueDays = State(initialValue: existing?.dueDays ?? 21)
        _minimum = State(initialValue: (existing?.minPaymentPercent ?? 5).fieldText)
    }

    private var isDebt: Bool { Account.isDebt(type) }
    private var typedBalance: Decimal? {
        let value = balance.isEmpty && existing == nil ? 0 : Decimal.typed(balance)
        return value.map { isDebt ? -$0 : $0 }
    }
    private var canSave: Bool {
        guard !name.trimmingCharacters(in: .whitespaces).isEmpty, typedBalance != nil else { return false }
        guard type == "credit" else { return true }
        return (limit.isEmpty || (Decimal.typed(limit) ?? 0) > 0) && (Decimal.typed(minimum) ?? 0) > 0
    }

    var body: some View {
        EditSheet(title: existing == nil ? "New account" : "Edit account", canSave: canSave, save: save) {
            Section {
                TextField("Name", text: $name)
                Picker("Type", selection: $type) {
                    ForEach(Account.types, id: \.self) { Text($0.capitalized).tag($0) }
                }
                Picker("Currency", selection: $currency) {
                    ForEach(Locale.commonISOCurrencyCodes, id: \.self) { Text($0).tag($0) }
                }
                .pickerStyle(.navigationLink)
            }
            Section {
                AmountField(title: isDebt ? "Amount you owe" : "Balance", text: $balance, allowsNegative: true)
            } footer: {
                if existing != nil { Text("Changing this sets the balance directly, without adding a transaction.") }
            }
            if type == "credit" {
                Section {
                    AmountField(title: "Credit limit", text: $limit)
                    Picker("Statement day", selection: $statementDay) {
                        Text("Not set").tag(0)
                        ForEach(1...31, id: \.self) { Text("\($0)").tag($0) }
                    }
                    Stepper("Due \(dueDays) days after", value: $dueDays, in: 1...28)
                    AmountField(title: "Minimum payment %", text: $minimum)
                } header: {
                    Text("Card")
                } footer: {
                    Text("The statement day is when the bank closes each month's statement.")
                }
            }
        }
    }

    private func save() async throws {
        guard let typedBalance else { return }
        var body: JSON = ["name": name.trimmingCharacters(in: .whitespaces), "type": type, "currency": currency]
        if type == "credit" {
            // Sent even when empty, which clears them.
            body.updateValue(Decimal.typed(limit), forKey: "credit_limit")
            body.updateValue(statementDay == 0 ? nil : statementDay, forKey: "statement_day")
            body["due_days"] = dueDays
            body["min_payment_percent"] = Decimal.typed(minimum)
        }
        if let existing {
            if typedBalance != existing.balance {
                body["balance"] = typedBalance
                body["expected_balance"] = existing.balance
            }
            try await model.change("PUT", "/accounts/\(existing.id)", body)
        } else {
            body["balance"] = typedBalance
            try await model.change("POST", "/accounts/", body)
        }
    }
}

struct PayForm: View {
    @Environment(AppModel.self) private var model
    let account: Account
    let sources: [Account]
    @State private var fromId: String
    @State private var amount: String
    @State private var date = Date.now

    init(account: Account, sources: [Account]) {
        self.account = account
        self.sources = sources
        let due = account.statement?.amountDue ?? 0
        let owed = max(0, -account.balance)
        _fromId = State(initialValue: (sources.first { $0.type == "checking" } ?? sources.first)?.id ?? "")
        _amount = State(initialValue: due > 0 ? due.fieldText : owed > 0 ? owed.fieldText : "")
    }

    private var choices: [(String, Decimal)] {
        guard let statement = account.statement, statement.amountDue > 0 else { return [] }
        return [("Amount due", statement.amountDue), ("Minimum", statement.minDue), ("Full balance", -account.balance)].filter { $0.1 > 0 }
    }

    var body: some View {
        EditSheet(title: "Pay \(account.name)", saveLabel: "Record", canSave: (Decimal.typed(amount) ?? 0) > 0 && !fromId.isEmpty, save: save) {
            Section {
                AmountField(title: "Amount", text: $amount)
                ForEach(choices, id: \.0) { choice in
                    Button { amount = choice.1.fieldText } label: {
                        LabeledContent(choice.0, value: choice.1.money(account.currency))
                    }
                }
            } footer: {
                Text("This only records the payment. It doesn't move any money.")
            }
            Section {
                if sources.isEmpty {
                    Text("You have no \(account.currency) account to pay from.").foregroundStyle(.secondary)
                } else {
                    Picker("From", selection: $fromId) { ForEach(sources) { Text($0.name).tag($0.id) } }
                }
                DatePicker("Date", selection: $date, displayedComponents: .date)
            }
        }
    }

    private func save() async throws {
        try await model.change("POST", "/transactions/", [
            "type": "transfer", "account_id": fromId, "to_account_id": account.id,
            "amount": Decimal.typed(amount), "date": Day.text(date), "description": "\(account.name) payment",
        ])
    }
}

struct StatementForm: View {
    @Environment(AppModel.self) private var model
    let account: Account
    let statement: CardStatement
    @State private var balance: String
    @State private var minimum: String
    @State private var dueDate: Date
    @State private var usesCalculated = false

    init(account: Account, statement: CardStatement) {
        self.account = account
        self.statement = statement
        _balance = State(initialValue: statement.balance.fieldText)
        _minimum = State(initialValue: statement.minPayment.fieldText)
        _dueDate = State(initialValue: Day.date(statement.dueDate))
    }

    var body: some View {
        EditSheet(title: "Edit statement", canSave: usesCalculated || (Decimal.typed(balance) != nil && Decimal.typed(minimum) != nil), save: save) {
            Section {
                AmountField(title: "Statement balance", text: $balance)
                AmountField(title: "Minimum payment", text: $minimum)
                DatePicker("Due date", selection: $dueDate, displayedComponents: .date)
            } footer: {
                Text("Copy these from your bank's statement of \(Day.label(statement.date)).")
            }
            .disabled(usesCalculated)
            if statement.isEntered { Toggle("Go back to the calculated figures", isOn: $usesCalculated) }
        }
    }

    private func save() async throws {
        var body: JSON = ["statement_date": statement.date]
        if !usesCalculated {
            body["balance"] = Decimal.typed(balance)
            body["min_payment"] = Decimal.typed(minimum)
            body["due_date"] = Day.text(dueDate)
        }
        try await model.change("PUT", "/accounts/\(account.id)/statement", body)
    }
}
