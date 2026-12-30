// astmetrics reads the Go files under a folder with the standard library parser and prints
// size and complexity numbers as JSON. It never judges the code and uses no network.
//
//	go run /opt/stage/astmetrics.go <code folder>
package main

import (
	"encoding/json"
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

type function struct {
	Name string `json:"name"`
	File string `json:"file"`
	Loc  int    `json:"loc"`
	CC   int    `json:"cc"`
}

type module struct {
	File string `json:"file"`
	Loc  int    `json:"loc"`
}

type result struct {
	Modules   []module   `json:"modules"`
	Functions []function `json:"functions"`
	Errors    []string   `json:"errors"`
}

var skip = map[string]bool{".git": true, "build": true, "vendor": true, "node_modules": true}

// complexity is 1 plus the decision points of one function body (the usual cyclomatic count).
func complexity(body *ast.BlockStmt) int {
	cc := 1
	ast.Inspect(body, func(n ast.Node) bool {
		switch x := n.(type) {
		case *ast.IfStmt, *ast.ForStmt, *ast.RangeStmt:
			cc++
		case *ast.CaseClause:
			if x.List != nil { // a `default` clause has no list
				cc++
			}
		case *ast.CommClause:
			if x.Comm != nil {
				cc++
			}
		case *ast.BinaryExpr:
			if x.Op == token.LAND || x.Op == token.LOR {
				cc++
			}
		}
		return true
	})
	return cc
}

// lines counts the lines of a file; a final newline does not start a new line.
func lines(src []byte) int {
	if len(src) == 0 {
		return 0
	}
	n := strings.Count(string(src), "\n")
	if src[len(src)-1] != '\n' {
		n++
	}
	return n
}

func receiver(d *ast.FuncDecl) string {
	if d.Recv == nil || len(d.Recv.List) == 0 {
		return ""
	}
	t := d.Recv.List[0].Type
	if s, ok := t.(*ast.StarExpr); ok {
		t = s.X
	}
	if id, ok := t.(*ast.Ident); ok {
		return id.Name + "."
	}
	return ""
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: astmetrics <code folder>")
		os.Exit(2)
	}
	root := os.Args[1]
	out := result{Modules: []module{}, Functions: []function{}, Errors: []string{}}
	fset := token.NewFileSet()
	_ = filepath.Walk(root, func(path string, info os.FileInfo, err error) error {
		if err != nil {
			return nil
		}
		if info.IsDir() {
			if skip[info.Name()] && path != root {
				return filepath.SkipDir
			}
			return nil
		}
		if !strings.HasSuffix(path, ".go") {
			return nil
		}
		rel, _ := filepath.Rel(root, path)
		src, rerr := os.ReadFile(path)
		if rerr != nil {
			out.Errors = append(out.Errors, rel+": "+rerr.Error())
			return nil
		}
		file, perr := parser.ParseFile(fset, path, src, 0)
		if perr != nil {
			out.Errors = append(out.Errors, rel+": "+perr.Error())
			return nil
		}
		out.Modules = append(out.Modules, module{File: rel, Loc: lines(src)})
		for _, decl := range file.Decls {
			d, ok := decl.(*ast.FuncDecl)
			if !ok || d.Body == nil {
				continue
			}
			start, end := fset.Position(d.Pos()).Line, fset.Position(d.End()).Line
			out.Functions = append(out.Functions, function{
				Name: receiver(d) + d.Name.Name, File: rel, Loc: end - start + 1, CC: complexity(d.Body),
			})
		}
		return nil
	})
	sort.Slice(out.Modules, func(i, j int) bool { return out.Modules[i].File < out.Modules[j].File })
	enc := json.NewEncoder(os.Stdout)
	enc.SetIndent("", " ")
	_ = enc.Encode(out)
}
