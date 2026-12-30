// AstMetrics reads the Java files under a folder with the JDK's own parser (no compiling, no
// network) and prints size and complexity numbers as JSON. It never judges the code.
//
//   java AstMetrics.java <code folder>
import com.sun.source.tree.*;
import com.sun.source.util.JavacTask;
import com.sun.source.util.SourcePositions;
import com.sun.source.util.TreeScanner;
import com.sun.source.util.Trees;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import java.util.stream.*;
import javax.tools.*;

public class AstMetrics {
    static final Set<String> SKIP = Set.of(".git", "build", ".gradle", "target", "node_modules", "bin");

    record Module(String file, int loc) {}
    record Function(String name, String file, int loc, int cc) {}

    /** 1 plus the decision points of one body; does not look into nested classes. */
    static class Complexity extends TreeScanner<Void, Void> {
        int cc = 1;
        @Override public Void visitIf(IfTree t, Void p) { cc++; return super.visitIf(t, p); }
        @Override public Void visitForLoop(ForLoopTree t, Void p) { cc++; return super.visitForLoop(t, p); }
        @Override public Void visitEnhancedForLoop(EnhancedForLoopTree t, Void p) { cc++; return super.visitEnhancedForLoop(t, p); }
        @Override public Void visitWhileLoop(WhileLoopTree t, Void p) { cc++; return super.visitWhileLoop(t, p); }
        @Override public Void visitDoWhileLoop(DoWhileLoopTree t, Void p) { cc++; return super.visitDoWhileLoop(t, p); }
        @Override public Void visitCatch(CatchTree t, Void p) { cc++; return super.visitCatch(t, p); }
        @Override public Void visitConditionalExpression(ConditionalExpressionTree t, Void p) { cc++; return super.visitConditionalExpression(t, p); }
        @Override public Void visitCase(CaseTree t, Void p) {
            boolean isDefault = t.getLabels().stream().allMatch(l -> l instanceof DefaultCaseLabelTree);
            if (!t.getLabels().isEmpty() && !isDefault) cc++;
            return super.visitCase(t, p);
        }
        @Override public Void visitBinary(BinaryTree t, Void p) {
            if (t.getKind() == Tree.Kind.CONDITIONAL_AND || t.getKind() == Tree.Kind.CONDITIONAL_OR) cc++;
            return super.visitBinary(t, p);
        }
        @Override public Void visitClass(ClassTree t, Void p) { return null; }
    }

    static String esc(String s) {
        StringBuilder b = new StringBuilder();
        for (char c : s.toCharArray()) {
            if (c == '"' || c == '\\') b.append('\\').append(c);
            else if (c < 0x20) b.append(String.format("\\u%04x", (int) c));
            else b.append(c);
        }
        return b.toString();
    }

    static int lines(String src) {
        if (src.isEmpty()) return 0;
        int n = (int) src.chars().filter(c -> c == '\n').count();
        return src.endsWith("\n") ? n : n + 1;
    }

    public static void main(String[] args) throws IOException {
        if (args.length != 1) { System.err.println("usage: AstMetrics <code folder>"); System.exit(2); }
        Path root = Paths.get(args[0]);
        List<Path> files;
        try (Stream<Path> walk = Files.walk(root)) {
            files = walk.filter(Files::isRegularFile)
                .filter(f -> f.toString().endsWith(".java"))
                .filter(f -> root.relativize(f).toString().isEmpty() || StreamSupport.stream(root.relativize(f).spliterator(), false).noneMatch(x -> SKIP.contains(x.toString())))
                .sorted().collect(Collectors.toList());
        }
        List<Module> modules = new ArrayList<>();
        List<Function> functions = new ArrayList<>();
        List<String> errors = new ArrayList<>();
        JavaCompiler compiler = ToolProvider.getSystemJavaCompiler();
        if (compiler == null) { System.err.println("no JDK compiler in this runtime"); System.exit(3); }
        DiagnosticCollector<JavaFileObject> diags = new DiagnosticCollector<>();
        try (StandardJavaFileManager fm = compiler.getStandardFileManager(diags, null, null)) {
            JavacTask task = (JavacTask) compiler.getTask(null, fm, diags, List.of("-proc:none"), null, fm.getJavaFileObjectsFromPaths(files));
            Trees trees = Trees.instance(task);
            SourcePositions pos = trees.getSourcePositions();
            for (CompilationUnitTree unit : task.parse()) {
                String rel = root.relativize(Paths.get(unit.getSourceFile().toUri())).toString();
                String src = Files.readString(Paths.get(unit.getSourceFile().toUri()));
                modules.add(new Module(rel, lines(src)));
                new TreeScanner<Void, String>() {
                    @Override public Void visitClass(ClassTree t, String owner) {
                        String name = t.getSimpleName().toString();
                        return super.visitClass(t, name.isEmpty() ? owner : name);
                    }
                    @Override public Void visitMethod(MethodTree m, String owner) {
                        if (m.getBody() != null) {
                            long s = pos.getStartPosition(unit, m), e = pos.getEndPosition(unit, m);
                            int loc = (int) (unit.getLineMap().getLineNumber(e) - unit.getLineMap().getLineNumber(s) + 1);
                            Complexity c = new Complexity();
                            m.getBody().accept(c, null);
                            String n = m.getName().contentEquals("<init>") ? owner : m.getName().toString();
                            functions.add(new Function(owner + "." + n, rel, loc, c.cc));
                        }
                        return super.visitMethod(m, owner);
                    }
                }.scan(unit, "");
            }
        }
        for (Diagnostic<? extends JavaFileObject> d : diags.getDiagnostics()) {
            if (d.getKind() == Diagnostic.Kind.ERROR) errors.add(d.getSource() == null ? d.getMessage(null) : Paths.get(d.getSource().toUri()).getFileName() + ":" + d.getLineNumber() + ": " + d.getMessage(null));
        }
        StringBuilder out = new StringBuilder("{\"modules\":[");
        out.append(modules.stream().map(m -> "{\"file\":\"" + esc(m.file()) + "\",\"loc\":" + m.loc() + "}").collect(Collectors.joining(",")));
        out.append("],\"functions\":[");
        out.append(functions.stream().map(f -> "{\"name\":\"" + esc(f.name()) + "\",\"file\":\"" + esc(f.file()) + "\",\"loc\":" + f.loc() + ",\"cc\":" + f.cc() + "}").collect(Collectors.joining(",")));
        out.append("],\"errors\":[");
        out.append(errors.stream().map(e -> "\"" + esc(e) + "\"").collect(Collectors.joining(",")));
        out.append("]}");
        System.out.println(out);
    }
}
