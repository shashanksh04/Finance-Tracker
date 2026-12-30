import SwiftUI

struct DashboardView: View {
    @Environment(AppModel.self) private var model
    @State private var data: Dashboard?
    @State private var problem: String?
    @State private var isAdding = false

    var body: some View {
        NavigationStack {
            Loaded(value: data, problem: problem, retry: load) { list($0) }
                .navigationTitle("Home")
                .toolbar { Button("Add transaction", systemImage: "plus") { isAdding = true }.disabled(model.accounts.isEmpty) }
                .sheet(isPresented: $isAdding) { TransactionForm(existing: nil) }
        }
        .task(id: model.changes) { await load() }
    }

    private func load() async {
        do {
            try await model.loadShared()
            data = try await model.api.get("/analysis/dashboard")
            problem = nil
        } catch {
            if let text = loadProblem(error) { problem = text }
        }
    }

    private func list(_ data: Dashboard) -> some View {
        List {
            if let problem { Label(problem, systemImage: "wifi.exclamationmark").foregroundStyle(.secondary) }
            Section {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Total balance").font(.subheadline).foregroundStyle(.secondary)
                    Text(data.totalBalance.money(model.currency))
                        .font(.largeTitle.bold()).minimumScaleFactor(0.5).lineLimit(1)
                }
                .accessibilityElement(children: .combine)
                LabeledContent {
                    Text(data.monthlyIncome.money(model.currency)).foregroundStyle(.green)
                } label: { Label("Income this month", systemImage: "arrow.down.left") }
                LabeledContent {
                    Text(data.monthlyExpenses.money(model.currency)).foregroundStyle(.primary)
                } label: { Label("Spent this month", systemImage: "arrow.up.right") }
            }
            if !data.upcomingBills.isEmpty {
                Section("Upcoming bills") {
                    ForEach(data.upcomingBills) { bill in
                        LabeledContent {
                            Text(bill.amount.money(model.currency)).foregroundStyle(.primary)
                        } label: {
                            Text(bill.name)
                            Text("Due \(Day.label(bill.dueDate))")
                        }
                    }
                }
            }
            if !data.budgetHealth.isEmpty {
                Section("Budgets") {
                    ForEach(Array(data.budgetHealth.enumerated()), id: \.offset) { _, budget in
                        Meter(title: budget.category,
                              value: "\(budget.spent.money(model.currency)) of \(budget.budgeted.money(model.currency))",
                              percent: budget.percentage, isOver: budget.spent > budget.budgeted)
                    }
                }
            }
            if !data.spendingByCategory.isEmpty {
                Section("Where it went this month") {
                    ForEach(Array(data.spendingByCategory.enumerated()), id: \.offset) { _, item in
                        Meter(title: [item.categoryIcon, item.categoryName].compactMap(\.self).joined(separator: " "),
                              value: item.amount.money(model.currency), percent: item.percentage)
                    }
                }
            }
            if !data.goalProgress.isEmpty {
                Section("Goals") {
                    ForEach(data.goalProgress) { goal in
                        Meter(title: goal.name, value: "\(Int(goal.progress.double.rounded()))%", percent: goal.progress)
                    }
                }
            }
            if !data.recentTransactions.isEmpty {
                Section("Recent") {
                    ForEach(data.recentTransactions) { entry in
                        LabeledContent {
                            AmountText(amount: entry.amount, kind: entry.type, currency: model.currency)
                        } label: {
                            Text(entry.description.isEmpty ? entry.type.title : entry.description)
                            Text(Day.label(entry.date))
                        }
                    }
                }
            }
        }
        .refreshable { await load() }
    }
}

struct Meter: View {
    let title, value: String
    let percent: Decimal
    var isOver = false

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(title)
                Spacer()
                Text(value).foregroundStyle(isOver ? .red : .secondary)
            }
            .font(.subheadline)
            ProgressView(value: min(max(percent.double, 0), 100), total: 100).tint(isOver ? .red : .accentColor)
        }
        .accessibilityElement(children: .combine)
    }
}

struct AmountText: View {
    let amount: Decimal
    let kind: Kind
    let currency: String

    var body: some View {
        switch kind {
        case .income: Text("+" + amount.money(currency)).foregroundStyle(.green)
        case .expense: Text("-" + amount.money(currency)).foregroundStyle(.primary)
        case .transfer: Text(amount.money(currency)).foregroundStyle(.secondary)
        }
    }
}
